"""Check visual close tracking with synthetic projects. OpenAI-Codex_SourceCode04."""

import gc
import unittest
from dataclasses import FrozenInstanceError, replace
from weakref import ref

from shadowplayer_worker.app.visual_close import VisualSaveHistory
from shadowplayer_worker.teaching.visual_teaching import (
    CHROMA_VALUE_COUNT,
    LUMA_VALUE_COUNT,
    VisualExample,
    VisualFeature,
    visual_examples_from_dict,
    visual_examples_to_dict,
)
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject


_FEATURE = VisualFeature((128,) * LUMA_VALUE_COUNT, (48,) * CHROMA_VALUE_COUNT, 1000, 128, 32)
_EXAMPLE = VisualExample(1, _FEATURE, 1, "Synthetic label", 0, 1, 0.0,
                         (0.1, 0.2, 0.7, 0.8), "keyboard")
_SECOND = replace(_EXAMPLE, example_id=2, relative_time_ms=25, action=0.5)


def _project(*rows: VisualExample) -> VisualTeachingProject:
    project = VisualTeachingProject()
    project.replace_examples(rows)
    return project


class VisualSaveHistoryTests(unittest.TestCase):
    def test_independent_projects_stay_unsaved_until_each_complete_group_is_verified(self):
        history = VisualSaveHistory()
        first = _project(_EXAMPLE)
        second = _project(_EXAMPLE)
        empty = _project()
        projects = (first, second, empty)

        before = history.snapshot(projects)
        self.assertEqual((before.unsaved_projects, before.unsaved_examples), (2, 2))
        self.assertEqual(history.snapshot(projects), before)
        with self.assertRaises(FrozenInstanceError):
            before.unsaved_projects = 0
        self.assertNotIn("Synthetic label", repr(before))

        verified = visual_examples_from_dict(visual_examples_to_dict(first.examples))
        self.assertTrue(history.remember((first,), (verified,)))
        remaining = history.snapshot(projects)
        self.assertEqual((remaining.unsaved_projects, remaining.unsaved_examples), (1, 1))
        self.assertEqual(history.snapshot((second,)).unsaved_projects, 1)
        self.assertTrue(history.remember((second,), (verified,)))
        complete = history.snapshot(projects)
        self.assertEqual((complete.unsaved_projects, complete.unsaved_examples), (0, 0))

    def test_removal_cancel_and_content_restoration(self):
        history = VisualSaveHistory()
        project = _project(_EXAMPLE, _SECOND)
        projects = (project,)
        saved_rows = project.examples
        self.assertTrue(history.remember(projects, (saved_rows,)))
        saved = history.snapshot(projects)
        plan = project.prepare_removal((2,))
        self.assertFalse(project.commit_removal(plan, confirmed=False))
        self.assertEqual(history.snapshot(projects), saved)

        self.assertTrue(project.commit_removal(plan, confirmed=True))
        changed = history.snapshot(projects)
        self.assertEqual((changed.unsaved_projects, changed.unsaved_examples), (1, 1))
        self.assertNotEqual(changed, saved)
        project.replace_examples(saved_rows)
        self.assertEqual(history.snapshot(projects), saved)

        self.assertTrue(project.commit_removal(project.prepare_removal((1, 2)), confirmed=True))
        cleared = history.snapshot(projects)
        self.assertEqual((cleared.unsaved_projects, cleared.unsaved_examples), (0, 0))
        self.assertNotEqual(cleared, saved)

    def test_equal_counts_still_detect_full_content_changes(self):
        history = VisualSaveHistory()
        project = _project(_EXAMPLE, _SECOND)
        projects = (project,)
        original = history.snapshot(projects)
        reordered = (
            replace(_SECOND, relative_time_ms=0),
            replace(_EXAMPLE, relative_time_ms=25),
        )
        variants = {
            "id": (replace(_EXAMPLE, example_id=3), _SECOND),
            "label": (replace(_EXAMPLE, label_id=2, confirmed_label="Other label"), _SECOND),
            "feature": (replace(_EXAMPLE, feature=replace(_FEATURE, contrast_q255=31)), _SECOND),
            "region": (replace(_EXAMPLE, normalized_region=(0.11, 0.2, 0.7, 0.8)), _SECOND),
            "source": (replace(_EXAMPLE, input_source="mouse"), _SECOND),
            "zero versus missing action": (replace(_EXAMPLE, action=None), _SECOND),
            "signed zero": (replace(_EXAMPLE, action=-0.0), _SECOND),
            "order": reordered,
        }
        for field_name, rows in variants.items():
            with self.subTest(field=field_name):
                project.replace_examples(rows)
                changed = history.snapshot(projects)
                self.assertEqual((changed.unsaved_projects, changed.unsaved_examples), (1, 2))
                self.assertNotEqual(changed, original)

    def test_remember_requires_exact_groups_and_keeps_previous_state_on_failure(self):
        history = VisualSaveHistory()
        first = _project(_EXAMPLE, _SECOND)
        second = _project(replace(_EXAMPLE, action=None))
        projects = (first, second)
        unsaved = history.snapshot(projects)
        wrong_groups = (
            (first.examples,),
            (first.examples, ()),
            (first.examples, (_EXAMPLE,)),
            (first.examples, ({"action": None},)),
            (first.examples, list(second.examples)),
            (tuple(reversed(first.examples)), second.examples),
        )
        for groups in wrong_groups:
            with self.subTest(group_count=len(groups)):
                self.assertFalse(history.remember(projects, groups))
                self.assertEqual(history.snapshot(projects), unsaved)
        self.assertFalse(history.remember((first, first), (first.examples, first.examples)))
        self.assertFalse(history.remember((), ()))
        self.assertTrue(history.remember(projects, (first.examples, second.examples)))

        saved = history.snapshot(projects)
        self.assertFalse(history.remember(projects, (first.examples, (_EXAMPLE,))))
        self.assertEqual(history.snapshot(projects), saved)

    def test_numeric_zero_representation_uses_the_confirmed_serialized_value(self):
        history = VisualSaveHistory()
        project = _project(replace(_EXAMPLE, action=0))
        self.assertIs(type(project.examples[0].action), float)
        noncanonical_readback = replace(_EXAMPLE)
        # Simulate noncanonical readback without changing the production normalizer.
        object.__setattr__(noncanonical_readback, "action", 0)
        self.assertFalse(history.remember((project,), ((noncanonical_readback,),)))
        self.assertEqual(history.snapshot((project,)).unsaved_examples, 1)
        self.assertTrue(history.remember((project,), ((_EXAMPLE,),)))

    def test_unknown_state_has_no_counts_and_cannot_validate_a_second_read(self):
        history = VisualSaveHistory()
        project = _project(_EXAMPLE)
        recorder = project.recorder
        self.assertTrue(history.remember((project,), (project.examples,)))
        clean = history.snapshot((project,))
        project.recorder = None
        unknown = history.snapshot((project,))
        self.assertIsNone(unknown.unsaved_projects)
        self.assertIsNone(unknown.unsaved_examples)
        self.assertNotEqual(unknown, history.snapshot((project,)))
        self.assertFalse(history.remember((project,), ((_EXAMPLE,),)))
        self.assertIsNone(history.snapshot((project, project)).unsaved_projects)
        project.recorder = recorder
        self.assertEqual(history.snapshot((project,)), clean)

    def test_snapshot_and_history_do_not_keep_projects_alive_or_match_replacements(self):
        history = VisualSaveHistory()
        project = _project(_EXAMPLE)
        self.assertTrue(history.remember((project,), (project.examples,)))
        saved = history.snapshot((project,))
        project_ref = ref(project)
        del project
        gc.collect()

        self.assertIsNone(project_ref())
        self.assertEqual(len(history._saved), 0)
        replacement = _project(_EXAMPLE)
        current = history.snapshot((replacement,))
        self.assertNotEqual(current, saved)
        self.assertEqual((current.unsaved_projects, current.unsaved_examples), (1, 1))


if __name__ == "__main__":
    unittest.main()
