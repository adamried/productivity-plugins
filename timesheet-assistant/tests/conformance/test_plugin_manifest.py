"""Agent Plugins v1.0.0 conformance checks for the plugin manifest.

The plugin ships the same manifest twice, on purpose:

    plugin.json                  Agent Plugins v1.0.0 (spec 4.1: manifest at the plugin root)
    .claude-plugin/plugin.json   Claude Code's only discovery path (verified on 2.1.277, 2.1.278)

Claude Code does not read a root ``plugin.json`` -- pointed at a directory that
has one, it reports "No manifest found in directory. Expected
.claude-plugin/marketplace.json or .claude-plugin/plugin.json". So dropping the
Claude copy would uninstall the plugin from its daily driver, and dropping the
root copy would make it unloadable by every conformant v1 client. Both stay
until Claude Code reads the root manifest, at which point the copy is deleted
and ``test_manifests_are_identical`` goes away with it.

Duplication is only safe if drift is impossible, which is what this module is
for. The two files must be byte-identical; every field the v1 closed set allows
is also accepted by Claude Code without a warning, so there is no field that
needs to differ.

These checks are stdlib-only and run on any OS with ``python3``:

    python3 -m unittest discover -s tests/conformance

They are a fast structural guard, not a full JSON Schema implementation. The
authoritative check is a real validator run against the published schema:

    npx ajv-cli@5 validate --spec=draft2020 \\
      -s tests/conformance/schemas/plugin.schema.json -d plugin.json

The vendored schema under ``schemas/`` is a byte copy of the published
https://agent-plugins.org/schemas/1.0.0/plugin.schema.json. It is vendored so
these checks need no network, matching the spec's rule that clients must not
retrieve a schema while loading a plugin.
"""

import json
import re
import subprocess
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
ROOT_MANIFEST = PLUGIN_ROOT / "plugin.json"
CLAUDE_MANIFEST = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"
SCHEMAS = Path(__file__).resolve().parent / "schemas"
SCHEMA = SCHEMAS / "plugin.schema.json"
MCP_SCHEMA = SCHEMAS / "mcp.schema.json"

CANONICAL_SCHEMA_ID = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
CANONICAL_MCP_SCHEMA_ID = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"


def load_schema():
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def load_mcp_schema():
    return json.loads(MCP_SCHEMA.read_text(encoding="utf-8"))


class ManifestPairTest(unittest.TestCase):
    """The root manifest and the Claude copy must not drift apart."""

    # Keys the Claude copy may add on top of the v1 manifest. Empty on
    # purpose -- see ClientExtensionLayoutTest for why `agents` is not here.
    CLAUDE_ONLY_KEYS = set()

    def setUp(self):
        self.root = json.loads(ROOT_MANIFEST.read_text(encoding="utf-8"))
        self.claude = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))

    def test_both_manifests_exist(self):
        self.assertTrue(ROOT_MANIFEST.is_file(), f"missing {ROOT_MANIFEST}")
        self.assertTrue(CLAUDE_MANIFEST.is_file(), f"missing {CLAUDE_MANIFEST}")

    def test_shared_fields_are_equal(self):
        self.assertEqual(
            self.root,
            {k: v for k, v in self.claude.items() if k not in self.CLAUDE_ONLY_KEYS},
            "plugin.json and .claude-plugin/plugin.json have drifted; edit "
            "plugin.json then copy it over .claude-plugin/plugin.json",
        )

    def test_manifests_are_byte_identical(self):
        # While CLAUDE_ONLY_KEYS is empty the copy is a literal `cp`, so hold
        # it to byte equality: formatting drift is drift.
        if self.CLAUDE_ONLY_KEYS:
            self.skipTest("copy carries Claude-only keys; parsed equality applies")
        self.assertEqual(ROOT_MANIFEST.read_bytes(), CLAUDE_MANIFEST.read_bytes())

    def test_copy_adds_nothing_unexpected(self):
        # A new Claude-only key is a deliberate decision, not something that
        # should slip in: it widens the gap the v1 manifest cannot express.
        self.assertEqual(
            set(self.claude) - set(self.root) - self.CLAUDE_ONLY_KEYS,
            set(),
            "unexpected Claude-only field; add it to CLAUDE_ONLY_KEYS with a reason",
        )

    def test_claude_agent_paths_resolve_inside_the_plugin(self):
        # Spec 4.1: every plugin-supplied path must stay within the plugin
        # root. Claude resolves these itself and fails the load if one is
        # missing, so a stale path here is a broken plugin on Adam's machine.
        for rel in self.claude.get("agents", []):
            with self.subTest(agent=rel):
                self.assertTrue(rel.startswith("./"), "must be plugin-relative")
                target = (PLUGIN_ROOT / rel).resolve()
                self.assertTrue(target.is_file(), f"agent path not found: {rel}")
                self.assertTrue(
                    target.is_relative_to(PLUGIN_ROOT),
                    "agent path escapes the plugin root",
                )


class RootManifestSchemaTest(unittest.TestCase):
    """Structural conformance of plugin.json against the vendored v1.0.0 schema."""

    def setUp(self):
        self.manifest = json.loads(ROOT_MANIFEST.read_text(encoding="utf-8"))
        self.schema = load_schema()

    def test_schema_is_the_published_one(self):
        self.assertEqual(self.schema.get("$id"), CANONICAL_SCHEMA_ID)

    def test_required_fields_present(self):
        for field in self.schema["required"]:
            with self.subTest(field=field):
                self.assertIn(field, self.manifest)

    def test_schema_field_is_canonical_identifier(self):
        expected = self.schema["properties"]["$schema"]["const"]
        self.assertEqual(self.manifest["$schema"], expected)

    def test_no_fields_outside_the_closed_set(self):
        # v1 sets additionalProperties: false, so an unknown key is a hard
        # validation failure, not a tolerated extra.
        self.assertFalse(self.schema.get("additionalProperties", True))
        allowed = set(self.schema["properties"])
        self.assertEqual(
            set(self.manifest) - allowed,
            set(),
            "manifest carries fields outside the v1 closed set",
        )

    def test_name_matches_spec_pattern(self):
        spec = self.schema["properties"]["name"]
        name = self.manifest["name"]
        self.assertRegex(name, spec["pattern"])
        self.assertGreaterEqual(len(name), spec["minLength"])
        self.assertLessEqual(len(name), spec["maxLength"])

    def test_author_fields_are_in_the_closed_set(self):
        author = self.manifest.get("author")
        if author is None:
            self.skipTest("no author block")
        allowed = set(self.schema["properties"]["author"]["properties"])
        self.assertEqual(set(author) - allowed, set())

    def test_keywords_are_strings(self):
        for keyword in self.manifest.get("keywords", []):
            with self.subTest(keyword=keyword):
                self.assertIsInstance(keyword, str)


class FixedLocationTest(unittest.TestCase):
    """Spec 6.1 fixed locations: skills/ and mcp.json.

    Spec 6.2: an absent fixed location must not be treated as an error, so the
    plugin shipping no mcp.json is conformant -- it declares no MCP servers of
    its own. Its adapters bind to whatever MCP tools the *host* already has
    connected, by tool-name variant table, which is not something mcp.json can
    express. If that ever changes and an mcp.json is added, this test starts
    checking it.
    """

    SKILL_NAME = re.compile(r"^(?!.*(?:--|\.\.))[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")

    def test_skills_directory_resolves_to_a_directory(self):
        self.assertTrue((PLUGIN_ROOT / "skills").is_dir())

    def test_each_skill_is_an_immediate_child_with_skill_md(self):
        # Spec 7.1: one skill per immediate child directory containing
        # SKILL.md; clients must not recurse deeper.
        skills = sorted(
            path for path in (PLUGIN_ROOT / "skills").iterdir() if path.is_dir()
        )
        self.assertTrue(skills, "no skills discovered")
        for skill in skills:
            with self.subTest(skill=skill.name):
                self.assertTrue((skill / "SKILL.md").is_file())
                self.assertRegex(skill.name, self.SKILL_NAME)

    def test_skill_frontmatter_name_matches_directory(self):
        for skill in sorted(
            path for path in (PLUGIN_ROOT / "skills").iterdir() if path.is_dir()
        ):
            with self.subTest(skill=skill.name):
                text = (skill / "SKILL.md").read_text(encoding="utf-8")
                match = re.search(r"^name:\s*(\S+)\s*$", text, re.MULTILINE)
                self.assertIsNotNone(match, "SKILL.md has no name in frontmatter")
                self.assertEqual(match.group(1), skill.name)

    def test_mcp_json_if_present_declares_servers(self):
        mcp = PLUGIN_ROOT / "mcp.json"
        if not mcp.exists():
            self.skipTest("plugin declares no MCP servers of its own (spec 6.2)")
        config = json.loads(mcp.read_text(encoding="utf-8"))
        self.assertEqual(config.get("$schema"), CANONICAL_MCP_SCHEMA_ID)
        self.assertIsInstance(config.get("mcpServers"), dict)
        self.assertEqual(set(config) - {"$schema", "mcpServers"}, set())


class VendoredSchemaTest(unittest.TestCase):
    """Both vendored schemas must stay byte copies of the published ones.

    ``plugin.schema.json`` is guarded by RootManifestSchemaTest because a
    manifest is validated against it on every run. ``mcp.schema.json`` has no
    such incidental guard: the plugin ships no mcp.json, so the test that would
    read it skips, and nothing else loads the file. Without this class the
    vendored copy could be swapped, truncated or bumped to another version and
    every test would still pass.
    """

    def test_mcp_schema_is_the_published_one(self):
        schema = load_mcp_schema()
        self.assertEqual(schema.get("$id"), CANONICAL_MCP_SCHEMA_ID)

    def test_mcp_schema_describes_the_expected_shape(self):
        # Guards against a well-formed but wrong document being vendored: the
        # published schema keys mcpServers and requires it alongside $schema.
        schema = load_mcp_schema()
        self.assertEqual(schema["properties"]["$schema"]["const"], CANONICAL_MCP_SCHEMA_ID)
        self.assertIn("mcpServers", schema["properties"])
        self.assertEqual(set(schema["required"]), {"$schema", "mcpServers"})


class ClientExtensionLayoutTest(unittest.TestCase):
    """Spec 8.2: client-specific files belong in a reverse-domain directory.

    Two directories knowingly deviate, both because Claude Code hardcodes them
    and neither can move without breaking the plugin on its daily driver:

    ``.claude-plugin/``
        Claude Code's only manifest location. Pointed at a plugin whose
        manifest is only at the root, it reports "No manifest found in
        directory."

    ``agents/``
        Where Claude Code discovers subagents. The manifest has an ``agents``
        field that takes plugin-relative file paths and looks like the
        supported way to relocate them -- ``claude plugin validate`` accepts it
        and even errors on a bad path -- but the runtime loader ignores it.
        Measured on 2.1.277 and re-measured on 2.1.278, by installing each
        layout into an isolated CLAUDE_CONFIG_DIR and reading the component
        inventory from ``claude plugin details``:

            agents/ at root, no manifest field ......... Agents (1)
            com.anthropic.claude-code/agents/ + field ... Agents (0)
            any other subdir + field .................... Agents (0)
            field given a directory instead of a file ... install rejected

        The relocated form installs cleanly and silently loads no subagent,
        so the failure would not surface until generate-timesheet Phase 2 ran
        without its collectors. Moving this directory needs Claude Code to
        honour the ``agents`` field at load time, not just at validation.

    Neither deviation costs portability: v1 defines exactly two component
    types, skills and MCP servers (spec 7), and conformant clients must ignore
    component types they do not support. A non-Claude client skips ``agents/``
    whether or not it sits under a namespace.
    """

    # Dot-prefixed client directories that are committed as part of the
    # package. `agents/` is the other deviation, covered by its own test.
    CLIENT_DOT_DIRS = {".claude-plugin"}

    def test_claude_subagent_is_where_claude_looks_for_it(self):
        self.assertTrue(
            (PLUGIN_ROOT / "agents" / "source-collector.md").is_file(),
            "Claude Code discovers subagents only at <plugin>/agents/; moving "
            "this file loads zero agents without reporting an error",
        )

    def test_claude_plugin_dir_is_the_only_tracked_deviation(self):
        # Dot-prefixed entries on disk are usually local caches (.pytest_cache,
        # .venv) that ship with nobody. Only committed ones are part of the
        # package, so ask git rather than the filesystem.
        tracked = subprocess.run(
            ["git", "ls-files", "-z", "--", "."],
            cwd=PLUGIN_ROOT,
            capture_output=True,
            text=True,
        )
        if tracked.returncode != 0:
            self.skipTest("not a git checkout")
        dotted_roots = {
            entry.split("/", 1)[0]
            for entry in tracked.stdout.split("\0")
            if entry.startswith(".") and "/" in entry
        }
        self.assertEqual(
            dotted_roots - self.CLIENT_DOT_DIRS,
            set(),
            "new client-specific root directory; move it under a reverse-domain "
            "namespace or record it in CLIENT_DOT_DIRS with a reason",
        )

    def test_no_stray_reverse_domain_namespaces(self):
        # The plugin currently needs no namespace directory. If one appears,
        # it should be because a client grew a real file-based extension --
        # not because a migration left one behind empty.
        namespaces = {
            path.name
            for path in PLUGIN_ROOT.iterdir()
            if path.is_dir() and "." in path.name and not path.name.startswith(".")
        }
        self.assertEqual(namespaces, set())


class OpenAIExtensionTest(unittest.TestCase):
    """The ``extensions.com.openai`` block must point at things that exist.

    Agent Plugins assigns no meaning to a namespace's contents, so the v1
    schema cannot catch a setup skill that was renamed or a listing string
    that outgrew OpenAI's published limits. A broken ``onboardingSkill`` path
    would install cleanly and leave the user with a setup action that starts
    nothing, so it is checked here against the package on disk.
    """

    def setUp(self):
        manifest = json.loads(ROOT_MANIFEST.read_text(encoding="utf-8"))
        self.openai = manifest["extensions"]["com.openai"]
        self.interface = self.openai["interface"]

    def test_every_extension_namespace_is_an_object(self):
        manifest = json.loads(ROOT_MANIFEST.read_text(encoding="utf-8"))
        for namespace, value in manifest["extensions"].items():
            with self.subTest(namespace=namespace):
                self.assertIsInstance(value, dict)

    def test_onboarding_skill_is_a_packaged_skill(self):
        path = self.openai["onboardingSkill"]
        self.assertTrue(path.startswith("./"), "path must be plugin-relative")
        target = (PLUGIN_ROOT / path).resolve()
        self.assertTrue(target.is_file(), f"onboardingSkill does not exist: {path}")
        self.assertEqual(target.name, "SKILL.md")
        self.assertEqual(target.parent.parent, (PLUGIN_ROOT / "skills").resolve())

    def test_listing_text_fits_the_published_limits(self):
        limits = {
            "displayName": 30,
            "shortDescription": 30,
            "longDescription": 4000,
            "developerName": 80,
        }
        for field, limit in limits.items():
            with self.subTest(field=field):
                self.assertTrue(self.interface[field].strip())
                self.assertLessEqual(len(self.interface[field]), limit)

    def test_starter_prompts_fit_the_published_limits(self):
        prompts = self.interface["defaultPrompt"]
        self.assertLessEqual(len(prompts), 3)
        self.assertEqual(len(prompts), len(set(prompts)), "prompts must be unique")
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                self.assertLessEqual(len(prompt), 128)
                self.assertNotIn("@", prompt, "omit app @mentions")

    def test_capability_labels_fit_the_published_limits(self):
        labels = self.interface["capabilities"]
        self.assertLessEqual(len(labels), 20)
        for label in labels:
            with self.subTest(label=label):
                self.assertLessEqual(len(label), 120)

    def test_no_asset_path_points_at_a_missing_file(self):
        for field in ("composerIcon", "composerIconDark", "logo", "logoDark"):
            if field in self.interface:
                with self.subTest(field=field):
                    self.assertTrue((PLUGIN_ROOT / self.interface[field]).is_file())


if __name__ == "__main__":
    unittest.main()
