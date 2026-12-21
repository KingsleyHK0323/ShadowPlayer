"""Synthetic standard-library tests for the video isolation guard."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from guard import FILM_IDS, audit_video_tree


def _storyboard(film_id: str) -> dict[str, object]:
    speech = "" if film_id in {"03-trailer", "05-hero"} else "Narration for this scene."
    caption = "" if film_id == "05-hero" else "Caption for this scene."
    scenes: list[dict[str, object]] = [{
        "id": "scene-01",
        "title": "Opening",
        "speech": speech,
        "caption": caption,
        "beats": [0, 1],
        "visual": {"description": "A synthetic scene."},
    }]
    if film_id == "02-website":
        scenes[0]["capture"] = "home-hero"
    return {
        "id": film_id,
        "title": f"Fixture {film_id}",
        "bpm": 96,
        "scenes": scenes,
        "modifiedBy": "OpenAI-Codex_test",
    }


class GuardFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "Website"
        self.root.mkdir()
        (self.root / "index.html").write_text("<!doctype html>", encoding="utf-8")
        videos = self.root / "videos"
        (videos / "shared").mkdir(parents=True)
        (videos / "tools").mkdir()
        (videos / "tools" / "render.mjs").write_text(
            "const outputs = ['01-tour.mp4', '02-website.webm'];\n",
            encoding="utf-8",
        )
        (videos / "shared" / "kit.jsx").write_text(
            "import React from 'react';\n"
            "import { Img, staticFile } from 'remotion';\n"
            "export const Brand = () => <Img src={staticFile('shadowplayer-app-icon.png')} />;\n",
            encoding="utf-8",
        )
        for film_id in FILM_IDS:
            folder = videos / film_id
            folder.mkdir()
            if film_id == "02-website":
                template = (
                    chr(96) + "site/" + chr(36) + "{captureId}.png" + chr(96)
                )
                index = (
                    "import React from 'react';\n"
                    "import { Img, staticFile } from 'remotion';\n"
                    "import { Brand } from '../shared/kit.jsx';\n"
                    "const captureId = typeof activeScene.capture === 'string' ? activeScene.capture : 'home-hero';\n"
                    "export const Scene = () => <Img src={staticFile("
                    + template
                    + ")} />;\n"
                )
            else:
                index = (
                    "import React from 'react';\n"
                    "import { Brand } from '../shared/kit.jsx';\n"
                    "export const Scene = () => <Brand />;\n"
                )
            (folder / "index.jsx").write_text(index, encoding="utf-8")
            (folder / "script.md").write_text(
                "Documentation may mention .mp4 render outputs and film concepts.\n",
                encoding="utf-8",
            )
            (folder / "storyboard.json").write_text(
                json.dumps(_storyboard(film_id)), encoding="utf-8"
            )
        (videos / "02-website" / "captures.json").write_text(
            json.dumps({
                "modifiedBy": "OpenAI-Codex_test",
                "captures": [{
                    "id": "home-hero",
                    "path": "index.html",
                    "selector": 'a[href="https://github.com/KingsleyHK0323/ShadowPlayer/releases"]',
                    "offset": 0,
                }],
            }),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def audit(self) -> list[str]:
        return audit_video_tree(self.root)

    def edit(self, film_id: str, text: str) -> None:
        path = self.root / "videos" / film_id / "index.jsx"
        path.write_text(text, encoding="utf-8")

    def test_valid_layout_capture_id_and_release_selector_pass(self) -> None:
        self.assertEqual(self.audit(), [])

    def test_allowed_package_imports_and_local_shared_import_pass(self) -> None:
        self.edit(
            "01-tour",
            "import React from 'react';\n"
            "import { Composition } from 'remotion';\n"
            "import gsap from 'gsap';\n"
            "import { Brand } from '../shared/kit.jsx';\n"
            "export const Scene = () => <Brand />;\n",
        )
        self.assertEqual(self.audit(), [])

    def test_side_effect_import_to_another_film_is_rejected(self) -> None:
        self.edit("01-tour", "import '../02-website/index.jsx';\n")
        self.assertTrue(any("local import escapes" in item for item in self.audit()))
        self.edit("01-tour", "import 'react';\n")
        self.assertEqual(self.audit(), [])

    def test_relative_import_to_another_film_is_rejected(self) -> None:
        self.edit("01-tour", "import OtherFilm from '../02-website/index.jsx';\n")
        self.assertTrue(any("local import escapes" in item for item in self.audit()))

    def test_cross_film_reexport_is_rejected(self) -> None:
        self.edit("01-tour", "export { Scene as Other } from '../03-trailer/index.jsx';\n")
        self.assertTrue(any("local import escapes" in item for item in self.audit()))

    def test_multiline_import_and_reexport_to_other_films_are_rejected(self) -> None:
        self.edit(
            "01-tour",
            "import {\n"
            "  Scene,\n"
            "} from\n"
            "  '../02-website/index.jsx';\n",
        )
        self.assertTrue(any("local import escapes" in item for item in self.audit()))
        self.edit(
            "01-tour",
            "export {\n"
            "  Scene as Other,\n"
            "} from\n"
            "  '../03-trailer/index.jsx';\n",
        )
        self.assertTrue(any("local import escapes" in item for item in self.audit()))

    def test_comments_and_multiline_allowed_package_imports_pass(self) -> None:
        self.edit(
            "01-tour",
            "// import '../02-website/index.jsx';\n"
            "/* export { Scene } from '../03-trailer/index.jsx'; */\n"
            "const note = 'The words import and export are ordinary copy.';\n"
            "import React\n"
            "  from /* comments are whitespace here */\n"
            "  'react';\n"
            "import {\n"
            "  Img,\n"
            "  staticFile,\n"
            "} from\n"
            "  'remotion';\n"
            "import {\n"
            "  Brand,\n"
            "} from\n"
            "  '../shared/kit.jsx';\n"
            "export const Scene = () => <Brand />;\n",
        )
        self.assertEqual(self.audit(), [])

    def test_dynamic_import_require_and_fetch_are_rejected(self) -> None:
        self.edit(
            "01-tour",
            "const load = () => import('../04-tutorial/index.jsx');\n"
            "const other = require('../05-hero/index.jsx');\n"
            "fetch('../02-website/index.html');\n",
        )
        report = self.audit()
        self.assertTrue(any("dynamic import/require" in item for item in report))
        self.assertTrue(any("dynamic or external resource loader" in item for item in report))

    def test_module_context_dynamic_loader_is_rejected(self) -> None:
        self.edit("01-tour", "const scenes = import.meta.glob('../02-website/*.jsx');\n")
        self.assertTrue(any("module-context dynamic loading" in item for item in self.audit()))

    def test_cross_film_symbol_reference_is_rejected(self) -> None:
        self.edit("01-tour", "const otherFilm = globalThis['02-website'];\n")
        self.assertTrue(any("cross-film path or symbol reference" in item for item in self.audit()))

    def test_shared_helper_cannot_import_an_individual_film(self) -> None:
        helper = self.root / "videos" / "shared" / "kit.jsx"
        helper.write_text("export { Scene } from '../01-tour/index.jsx';\n", encoding="utf-8")
        self.assertTrue(any("local import escapes" in item for item in self.audit()))

    def test_shared_helper_cannot_hold_a_cross_film_path_literal(self) -> None:
        helper = self.root / "videos" / "shared" / "kit.jsx"
        helper.write_text("export const source = '../05-hero/index.jsx';\n", encoding="utf-8")
        self.assertTrue(any("shared code must not reference a film" in item for item in self.audit()))

    def test_shared_json_cannot_name_a_film(self) -> None:
        data = self.root / "videos" / "shared" / "aliases.json"
        data.write_text(json.dumps({"alias": "01-tour"}), encoding="utf-8")
        self.assertTrue(any("cross-film path reference" in item for item in self.audit()))

    def test_cross_film_resource_literal_is_rejected(self) -> None:
        self.edit("01-tour", "const source = '../02-website/captures.json';\n")
        self.assertTrue(any("cross-film path or symbol reference" in item for item in self.audit()))

    def test_svg_resource_cannot_reference_another_film(self) -> None:
        asset = self.root / "videos" / "01-tour" / "mark.svg"
        asset.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><image href="../02-website/index.jsx" /></svg>',
            encoding="utf-8",
        )
        self.assertTrue(any("cross-film path or symbol reference" in item for item in self.audit()))

    def test_unapproved_static_file_path_is_rejected(self) -> None:
        self.edit("01-tour", "const frame = staticFile('../02-website/index.jsx');\n")
        report = self.audit()
        self.assertTrue(any("staticFile must name an approved" in item for item in report))
        self.assertTrue(any("cross-film path or symbol reference" in item for item in report))

    def test_poster_asset_is_not_an_allowed_film_input(self) -> None:
        self.edit("01-tour", "const poster = staticFile('poster/01-tour.webp');\n")
        self.assertTrue(any("staticFile must name an approved" in item for item in self.audit()))

    def test_named_static_images_are_allowed(self) -> None:
        self.edit(
            "01-tour",
            "import { Img, staticFile } from 'remotion';\n"
            "const icon = staticFile('shadowplayer-app-icon.png');\n"
            "const mark = staticFile('kingsley-watermark.webp');\n"
            "export const Scene = () => <Img src={icon} />;\n",
        )
        self.assertEqual(self.audit(), [])

    def test_img_sources_cannot_bypass_static_file(self) -> None:
        self.edit(
            "01-tour",
            "import { Img } from 'remotion';\n"
            "export const Scene = () => <Img src={externalImage} />;\n",
        )
        self.assertTrue(any("resource source must use Remotion Img" in item for item in self.audit()))

    def test_lowercase_html_img_loader_is_rejected(self) -> None:
        self.edit("01-tour", "export const Scene = () => <img src='poster.png' />;\n")
        self.assertTrue(any("preloaded video or clip processing" in item for item in self.audit()))

    def test_pre_rendered_video_input_and_clip_component_are_rejected(self) -> None:
        self.edit(
            "01-tour",
            "import { OffthreadVideo } from 'remotion';\n"
            "export const Scene = () => <OffthreadVideo src={staticFile('clip.mp4')} />;\n",
        )
        report = self.audit()
        self.assertTrue(any("preloaded video or clip processing" in item for item in report))
        self.assertTrue(any("pre-rendered video input" in item for item in report))

    def test_script_copy_can_mention_render_outputs(self) -> None:
        script = self.root / "videos" / "01-tour" / "script.md"
        script.write_text("The 02-website topic is discussed; render output is .mp4.\n", encoding="utf-8")
        self.assertEqual(self.audit(), [])

    def test_storyboard_visual_copy_is_not_a_file_dependency(self) -> None:
        path = self.root / "videos" / "01-tour" / "storyboard.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scenes"][0]["visual"] = "A presenter says clip.mp4 is an example, without loading it."
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.audit(), [])

    def test_narrated_film_requires_speech(self) -> None:
        path = self.root / "videos" / "01-tour" / "storyboard.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scenes"][0]["speech"] = ""
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(any("this film must contain narration" in item for item in self.audit()))

    def test_trailer_requires_captions_and_rejects_speech(self) -> None:
        path = self.root / "videos" / "03-trailer" / "storyboard.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scenes"][0]["speech"] = "Unexpected narration."
        data["scenes"][0]["caption"] = ""
        path.write_text(json.dumps(data), encoding="utf-8")
        report = self.audit()
        self.assertTrue(any("must not contain speech" in item for item in report))
        self.assertTrue(any("every 03-trailer scene must have a caption" in item for item in report))

    def test_unknown_site_capture_id_is_rejected(self) -> None:
        path = self.root / "videos" / "02-website" / "storyboard.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scenes"][0]["capture"] = "missing-capture"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(any("unknown Site capture id" in item for item in self.audit()))

    def test_capture_path_must_resolve_inside_website(self) -> None:
        manifest = self.root / "videos" / "02-website" / "captures.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["captures"][0]["path"] = "../../../../outside.html"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(any("escapes Website" in item for item in self.audit()))

    def test_tools_may_name_films_and_output_files(self) -> None:
        self.assertEqual(self.audit(), [])

    def test_missing_film_contract_file_is_rejected(self) -> None:
        (self.root / "videos" / "04-tutorial" / "script.md").unlink()
        self.assertTrue(any("script.md: required film file is missing" in item for item in self.audit()))

    def test_hero_must_be_single_scene_without_chapters_or_copy(self) -> None:
        path = self.root / "videos" / "05-hero" / "storyboard.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scenes"].append(dict(data["scenes"][0], id="scene-02"))
        data["scenes"][0]["chapter"] = "Unexpected chapter"
        path.write_text(json.dumps(data), encoding="utf-8")
        report = self.audit()
        self.assertTrue(any("exactly one scene" in item for item in report))
        self.assertTrue(any("must not define chapters" in item for item in report))

    def test_symlink_inside_video_tree_is_rejected_when_supported(self) -> None:
        target = self.root / "videos" / "01-tour" / "script.md"
        link = self.root / "videos" / "01-tour" / "linked-script.md"
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable in this environment")
        self.assertTrue(any("reparse point is forbidden" in item for item in self.audit()))


if __name__ == "__main__":
    unittest.main()
# OpenAI-Codex_film44_isolation_qa
