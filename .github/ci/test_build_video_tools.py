# Authored by: OpenAI-Codex_Ffmpeg52
# Modified by: OpenAI-Codex_FfmpegWinP
# Modified by: OpenAI-Codex_FfmpegBuildQ
# Modified by: OpenAI-Codex_FfmpegBuildQ (fixed hosted diagnostics)
# Modified by: OpenAI-Codex_FfmpegRepair
# Modified by: OpenAI-Codex_FfmpegTiming
"""Offline contracts for the hosted FFmpeg builder. No network or compilation."""

import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, call, patch

import build_video_tools as video


# FFmpeg's official license banner wraps the grant across lines.
LGPL_TEXT = ("ffmpeg is free software; you can redistribute it and/or\n"
             "modify it under the terms of the GNU Lesser General Public\n"
             "License as published by the Free Software Foundation; either\n"
             "version 2.1 of the License, or (at your option) any later version.\n")


class VideoContractTests(unittest.TestCase):
    def test_lgpl_banner_requires_unambiguous_grant(self):
        self.assertTrue(video.lgpl21_or_later(LGPL_TEXT))
        self.assertTrue(video.lgpl21_or_later(LGPL_TEXT.replace("\n", "\r\n")))
        for text in (LGPL_TEXT.replace("version 2.1", "version 3"),
                     LGPL_TEXT.replace("any later version", "this version only"),
                     LGPL_TEXT.replace("Lesser ", ""),
                     LGPL_TEXT + "GNU General Public License",
                     LGPL_TEXT + "GPLv3", LGPL_TEXT + "LGPL-3.0",
                     LGPL_TEXT + "non-free", LGPL_TEXT + "not legally redistributable",
                     "GNU Lesser General Public License"):
            with self.subTest(text=text):
                self.assertFalse(video.lgpl21_or_later(text))

    def test_protocol_schema_checks_both_directions(self):
        report = "Supported file protocols:\nInput:\n  fd\n  file\n  pipe\nOutput:\n  fd\n  file\n  pipe\n"
        self.assertTrue(video.protocol_schema(report))
        self.assertTrue(video.protocol_schema(report.replace("\n", "\r\n")))
        for bad in (report.replace("Output:\n  fd\n", "Output:\n"),
                    report + "  https\n", report.replace("  fd\n", "  fd\n  fd\n", 1),
                    report.replace("Output:", "Input:")):
            with self.subTest(bad=bad):
                self.assertFalse(video.protocol_schema(bad))

    # OpenAI-Codex_HeaderSmokeAG: Bind decoded reports to the forced container.
    def test_probe_schema_rejects_unexpected_or_ambiguous_fields(self):
        stream = {"codec_name": "mpeg4", "codec_tag_string": "mp4v", "width": 64, "height": 48,
                  "nb_read_frames": "2"}
        frames = [{"pts_time": "0.000000"}, {"pts_time": "0.500000"}]
        doc = {"streams": [stream], "frames": frames, "programs": [], "stream_groups": [],
               "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"}}
        report = json.dumps(doc)
        self.assertTrue(video.probe_schema(report, "mpeg4", "mov"))
        for demuxer, codec, format_name, tag in (
                ("mov", "mpeg4", "mov,mp4,m4a,3gp,3g2,mj2", "mp4v"),
                ("matroska", "ffv1", "matroska,webm", "opaque"),
                ("matroska", "vp8", "matroska,webm", "opaque"),
                ("avi", "mpeg4", "avi", "opaque")):
            valid = doc | {"streams": [stream | {"codec_name": codec, "codec_tag_string": tag}],
                           "format": {"format_name": format_name}}
            with self.subTest(demuxer=demuxer, codec=codec):
                self.assertIsNone(video.probe_issue(json.dumps(valid), codec, demuxer))
                wrong_format = valid | {"format": {"format_name": "wrong"}}
                self.assertEqual(video.probe_issue(json.dumps(wrong_format), codec, demuxer), "format")
                wrong_codec = valid | {"streams": [valid["streams"][0] | {"codec_name": "wrong"}]}
                self.assertEqual(video.probe_issue(json.dumps(wrong_codec), codec, demuxer), "codec")
        for bad in (
                {**doc, "streams": [stream, stream]},
                {**doc, "streams": [{**stream, "width": 64.0}]},
                {**doc, "streams": [{**stream, "extra": 1}]},
                {**doc, "programs": [1]}, {**doc, "unexpected": []},
                {key: value for key, value in doc.items() if key != "format"},
                {**doc, "frames": frames[:1]},
                {**doc, "frames": [{"pts_time": "0.000000", "extra": 1}, frames[1]]}):
            with self.subTest(bad=bad):
                self.assertEqual(video.probe_issue(json.dumps(bad), "mpeg4", "mov"), "fields")
        self.assertEqual(video.probe_issue(json.dumps(doc | {"streams": [stream | {"codec_tag_string": "avc1"}]}),
                                           "mpeg4", "mov"), "tag")
        self.assertEqual(video.probe_issue(report, "mpeg4", "matroska"), "codec")
        for times in (("0.500000", "0.000000"), ("0.000000", "0.000000"),
                      ("0.000000", "0.500001"), ("0", "0.5"), ("NaN", "0.500000"),
                      (0, 0.5), ("0.000000", None)):
            with self.subTest(times=times):
                changed = {**doc, "frames": [{"pts_time": value} for value in times]}
                self.assertEqual(video.probe_issue(json.dumps(changed), "mpeg4", "mov"), "timing")
        for bad in (report.replace('"width": 64', '"width": 64, "width": 64'),
                    report.replace('"pts_time": "0.500000"', '"pts_time": "0.500000", "pts_time": "0.500000"'),
                    report.replace('"width": 64', '"width": NaN'), "x" * 16385):
            self.assertEqual(video.probe_issue(bad, "mpeg4", "mov"), "fields")
        self.assertEqual(video.probe_issue(report, "unknown", "mov"), "codec")
        self.assertEqual(video.probe_issue(report, "ffv1", "matroska"), "codec")

    def test_probe_command_path_and_process_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            command, fixture = root / "ffprobe", root / "synthetic.mkv"
            with self.assertRaises(video.StageFailure) as failure:
                video.probe_fixture(command, fixture, "matroska", "ffv1")
            self.assertEqual(str(failure.exception), "synthetic-probe-command")
            command.write_bytes(b"synthetic command")
            with self.assertRaises(video.StageFailure) as failure:
                video.probe_fixture(command, fixture, "matroska", "ffv1")
            self.assertEqual(str(failure.exception), "synthetic-probe-path")
            fixture.write_bytes(b"synthetic fixture")
            for error in (OSError("private path"), video.subprocess.CalledProcessError(1, "private"),
                          video.subprocess.TimeoutExpired("private", 60)):
                with self.subTest(error=type(error).__name__), patch.object(video, "run", side_effect=error):
                    with self.assertRaises(video.StageFailure) as failure:
                        video.probe_fixture(command, fixture, "matroska", "ffv1")
                    self.assertEqual(str(failure.exception), "synthetic-probe-process")
            report = json.dumps({"streams": [{"codec_name": "ffv1", "width": 64, "height": 48,
                                               "nb_read_frames": "2", "codec_tag_string": "opaque"}],
                                 "frames": [{"pts_time": "0.000000"}, {"pts_time": "0.500000"}],
                                 "format": {"format_name": "matroska,webm"}})
            with patch.object(video, "run", return_value=report) as run:
                video.probe_fixture(command, fixture, "matroska", "ffv1")
                arguments = run.call_args.args[0]
                self.assertIn("stream=codec_name,codec_tag_string,width,height,nb_read_frames:frame=pts_time:format=format_name", arguments)
                self.assertNotIn("r_frame_rate", " ".join(arguments))
                self.assertEqual(arguments[-2:], ["-i", "fd:"])

    # OpenAI-Codex_ProbeSmokeAE: Keep decoded and header-only rounds distinct.
    def test_smoke_reports_each_fixed_phase(self):
        with patch.object(video, "synthetic_ivf", return_value=Path("unused")), \
             patch.object(video, "encode_fixture") as encode, \
             patch.object(video, "probe_fixture") as probe, \
             patch.object(video, "probe_header_fixture", return_value="header") as header, \
             patch.object(video, "decode_fixture") as decode:
            for phase, operation, code in (("encode", encode, "encode"), ("probe", probe, "probe"),
                                           ("header", header, "header-probe"), ("decode", decode, "decode")):
                operation.side_effect = RuntimeError("untrusted")
                with self.subTest(phase=phase), self.assertRaises(video.StageFailure) as failure:
                    video.smoke(Path("unused"), Path("unused"), Path("unused"))
                self.assertEqual(str(failure.exception), "synthetic-mp4-" + code)
                operation.side_effect = None

    def test_header_probe_shape_and_private_data(self):
        stream = {"index": 0, "codec_type": "video", "codec_name": "mpeg4", "codec_tag_string": "opaque",
                  "width": 64, "height": 48, "disposition": {"attached_pic": 0}}
        report = {"streams": [stream], "chapters": [], "programs": [], "format": {"format_name": "avi"}}
        def issue(payload):
            return video.header_probe_issue(payload, "avi", "avi")

        self.assertIsNone(issue(json.dumps(report)))
        cases = (
            ("shape", "private path"),
            ("shape", json.dumps(report | {"streams": []})),
            ("shape", json.dumps(report | {"streams": [stream, stream]})),
            ("shape", json.dumps(report | {"streams": [stream | {"codec_type": "audio"}]})),
            ("shape", '{"streams":[],"streams":[]}'),
            ("shape", '{"streams":NaN}'),
            ("size", "x" * 65537),
            ("size", json.dumps(report | {"streams": [stream | {"width": 63}]})),
            ("size", json.dumps(report | {"streams": [stream | {"height": True}]})),
            ("index", json.dumps(report | {"streams": [stream | {"index": False}]})),
            ("index", json.dumps(report | {"streams": [stream | {"index": 1}]})),
            ("disposition", json.dumps(report | {"streams": [stream | {"disposition": {"attached_pic": False}}]})),
            ("disposition", json.dumps(report | {"streams": [stream | {"disposition": {"attached_pic": 1}}]})),
            ("references", json.dumps(report | {"chapters": [{"id": 1}]})),
            ("references", json.dumps(report | {"programs": None})),
            ("codec", json.dumps(report | {"streams": [stream | {"codec_name": "ffv1"}]})),
            ("format", json.dumps(report | {"format": {"format_name": "matroska,webm"}})),
            ("shape", json.dumps({"streams": [stream]})),
        )
        for reason, payload in cases:
            with self.subTest(reason=reason):
                self.assertEqual(issue(payload), reason)

    def test_header_fixture_identity_at_positive_and_zero_dimensions(self):
        formats = {"mov": "mov,mp4,m4a,3gp,3g2,mj2", "matroska": "matroska,webm", "avi": "avi"}
        for extension, demuxer, _muxer, codec in video.SYNTHETIC_CASES:
            tag = "mp4v" if demuxer == "mov" else "opaque"
            stream = {"index": 0, "codec_type": "video", "codec_name": codec, "codec_tag_string": tag,
                      "width": 64, "height": 48, "disposition": {"attached_pic": 0}}
            report = {"streams": [stream], "format": {"format_name": formats[demuxer]}}
            with self.subTest(extension=extension):
                self.assertIsNone(video.header_probe_issue(json.dumps(report), extension, demuxer))
                for dimensions in ((64, 48), (0, 0)):
                    changed = stream | {"width": dimensions[0], "height": dimensions[1]}
                    for field, value, reason in (("codec_name", "wrong", "codec"),):
                        bad = report | {"streams": [changed | {field: value}]}
                        self.assertEqual(video.header_probe_issue(json.dumps(bad), extension, demuxer), reason)
                    bad = report | {"streams": [changed], "format": {"format_name": "wrong"}}
                    self.assertEqual(video.header_probe_issue(json.dumps(bad), extension, demuxer), "format")
                    if demuxer == "mov":
                        bad = report | {"streams": [changed | {"codec_tag_string": "avc1"}]}
                        self.assertEqual(video.header_probe_issue(json.dumps(bad), extension, demuxer), "tag")
                    expected = None if dimensions == (64, 48) else ("mov-stsd" if demuxer == "mov" else "size")
                    self.assertEqual(video.header_probe_issue(json.dumps(report | {"streams": [changed]}),
                                                              extension, demuxer), expected)

    def test_header_probe_uses_reopened_fd_and_exact_rust_options(self):
        aliases = {"mov": "mov,mp4,m4a,3gp,3g2,mj2", "matroska": "matroska,webm", "avi": "avi"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            command = root / "ffprobe"
            command.write_bytes(b"synthetic command")
            for extension, demuxer, _muxer, codec in video.SYNTHETIC_CASES:
                tag = "mp4v" if demuxer == "mov" else "opaque"
                report = json.dumps({"streams": [{"index": 0, "codec_type": "video", "codec_name": codec,
                                                  "codec_tag_string": tag, "width": 64, "height": 48,
                                                  "disposition": {"attached_pic": 0}}],
                                     "format": {"format_name": aliases[demuxer]}})
                fixture = root / ("synthetic." + extension)
                fixture.write_bytes(b"synthetic fixture")
                with self.subTest(extension=extension), patch.object(video, "run", return_value=report) as run:
                    video.probe_header_fixture(command, fixture, extension, demuxer)
                    args = [str(command), "-max_alloc", "268435456", "-protocol_whitelist", "fd",
                            "-format_whitelist", aliases[demuxer], "-probesize", "8388608",
                            "-analyzeduration", "5000000", "-f", demuxer]
                    if demuxer == "mov":
                        args.extend(["-enable_drefs", "0", "-use_absolute_path", "0"])
                    args.extend(["-v", "error", "-nofind_stream_info", "-show_entries",
                                 "stream=index,codec_type,codec_name,codec_tag_string,width,height:stream_disposition=attached_pic:format=format_name:chapter=id:program=program_id",
                                 "-of", "json", "-i", "fd:"])
                    self.assertEqual(run.call_args.args[0], args)
                    self.assertEqual(run.call_args.kwargs["cwd"], root)
                    self.assertEqual(run.call_args.kwargs["env"], {})
                    self.assertEqual(run.call_args.kwargs["timeout"], 60)
                    self.assertTrue(run.call_args.kwargs["stdin"].closed)

    def test_header_probe_reopens_after_counted_probe(self):
        counted = json.dumps({"streams": [{"codec_name": "mpeg4", "codec_tag_string": "mp4v",
                                          "width": 64, "height": 48, "nb_read_frames": "2"}],
                              "frames": [{"pts_time": "0.000000"}, {"pts_time": "0.500000"}],
                              "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"}})
        header = json.dumps({"streams": [{"index": 0, "codec_type": "video", "codec_name": "mpeg4",
                                          "codec_tag_string": "mp4v", "width": 64, "height": 48,
                                          "disposition": {"attached_pic": 0}}],
                             "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"}})
        inputs = []

        def capture(args, **kwargs):
            incoming = kwargs["stdin"]
            inputs.append((incoming, incoming.tell(), incoming.read(1)))
            return counted if "-count_frames" in args else header

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            command, fixture = root / "ffprobe", root / "synthetic.mp4"
            command.write_bytes(b"synthetic command")
            fixture.write_bytes(b"synthetic fixture")
            with patch.object(video, "run", side_effect=capture) as run:
                video.probe_fixture(command, fixture, "mov", "mpeg4")
                video.probe_header_fixture(command, fixture, "mp4", "mov")
            self.assertEqual(run.call_count, 2)
            self.assertIsNot(inputs[0][0], inputs[1][0])
            self.assertEqual([entry[1:] for entry in inputs], [(0, b"s"), (0, b"s")])
            self.assertTrue(all(entry[0].closed for entry in inputs))
            self.assertIn("-count_frames", run.call_args_list[0].args[0])
            self.assertNotIn("-count_frames", run.call_args_list[1].args[0])

    def test_header_probe_failure_codes_are_fixed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            command, fixture = root / "ffprobe", root / "synthetic.mp4"
            with self.assertRaises(video.StageFailure) as error:
                video.probe_header_fixture(command, fixture, "mp4", "mov")
            self.assertEqual(str(error.exception), "synthetic-mp4-header-command")
            command.write_bytes(b"synthetic command")
            with self.assertRaises(video.StageFailure) as error:
                video.probe_header_fixture(command, fixture, "mp4", "mov")
            self.assertEqual(str(error.exception), "synthetic-mp4-header-path")
            fixture.write_bytes(b"synthetic fixture")
            for failure in (OSError("private"), video.subprocess.CalledProcessError(1, "private"),
                            video.subprocess.TimeoutExpired("private", 60)):
                with self.subTest(failure=type(failure).__name__), patch.object(video, "run", side_effect=failure):
                    with self.assertRaises(video.StageFailure) as error:
                        video.probe_header_fixture(command, fixture, "mp4", "mov")
                    self.assertEqual(str(error.exception), "synthetic-mp4-header-process")
            with patch.object(video, "run", return_value="private path"):
                with self.assertRaises(video.StageFailure) as error:
                    video.probe_header_fixture(command, fixture, "mp4", "mov")
                self.assertEqual(str(error.exception), "synthetic-mp4-header-shape")
            with self.assertRaises(video.StageFailure) as error:
                video.probe_header_fixture(command, fixture, "private", "mov")
            self.assertEqual(str(error.exception), "synthetic-header-format")
    # OpenAI-Codex_HeaderSmokeAG: Construct a minimal, synthetic visual sample table.
    @staticmethod
    def mov_fixture(*, dimensions=(64, 48), reference=1, local=True, handler=b"vide",
                    entry_kind=b"mp4v", duplicate_track=False, duplicate_entry=False,
                    misplaced=False):
        def box(kind, payload):
            return (len(payload) + 8).to_bytes(4, "big") + kind + payload

        entry = bytearray(78)
        entry[6:8] = reference.to_bytes(2, "big")
        entry[24:26] = dimensions[0].to_bytes(2, "big")
        entry[26:28] = dimensions[1].to_bytes(2, "big")
        sample = box(entry_kind, bytes(entry))
        entries = sample + (sample if duplicate_entry else b"")
        stsd = box(b"stsd", bytes(4) + (1).to_bytes(4, "big") + entries)
        url = box(b"url ", b"\x00\x00\x00\x01" if local else bytes(4))
        dref = box(b"dref", bytes(4) + (1).to_bytes(4, "big") + url)
        minf = box(b"minf", box(b"dinf", dref) + box(b"stbl", b"" if misplaced else stsd))
        hdlr = box(b"hdlr", bytes(8) + handler)
        track = box(b"trak", box(b"mdia", hdlr + minf + (stsd if misplaced else b"")))
        return box(b"ftyp", b"synthetic") + box(b"moov", track + (track if duplicate_track else b""))

    def test_mov_stsd_requires_unique_local_video_entry(self):
        good = self.mov_fixture()
        self.assertIsNone(video.mov_stsd_issue(good))
        cases = (
            (self.mov_fixture(dimensions=(63, 48)), "size"),
            (self.mov_fixture(reference=0), "dref"),
            (self.mov_fixture(local=False), "dref"),
            (self.mov_fixture(handler=b"soun"), "container"),
            (self.mov_fixture(entry_kind=b"avc1"), "stsd"),
            (self.mov_fixture(duplicate_track=True), "container"),
            (self.mov_fixture(duplicate_entry=True), "stsd"),
            (self.mov_fixture(misplaced=True), "stsd"),
            (good[:-1], "container"),
            (b"\x00\x00\x00\x00moov", "container"),
            (b"\x00\x00\x00\x01moov", "container"),
            (b"x" * 1048577, "size"),
        )
        for payload, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(video.mov_stsd_issue(payload), reason)

    def test_zero_header_dimensions_require_exact_mov_identity(self):
        stream = {"index": 0, "codec_type": "video", "codec_name": "mpeg4",
                  "codec_tag_string": "mp4v", "width": 0, "height": 0,
                  "disposition": {"attached_pic": 0}}
        doc = {"streams": [stream], "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"}}
        for extension in ("mp4", "mov"):
            self.assertEqual(video.header_probe_issue(json.dumps(doc), extension, "mov"), "mov-stsd")
        for changes, reason in (({"width": False}, "size"), ({"height": 0.0}, "size"),
                                ({"width": 64}, "size"), ({"codec_name": "h264"}, "codec"),
                                ({"codec_tag_string": "avc1"}, "tag")):
            with self.subTest(changes=changes):
                self.assertEqual(video.header_probe_issue(json.dumps(doc | {"streams": [stream | changes]}),
                                                         "mp4", "mov"), reason)
        self.assertEqual(video.header_probe_issue(json.dumps(doc), "mkv", "matroska"), "codec")
        self.assertEqual(video.header_probe_issue(json.dumps(doc), "mp4", "avi"), "format")
        self.assertEqual(video.header_probe_issue(json.dumps({"streams": [stream]}), "mp4", "mov"), "shape")
        missing = dict(stream)
        del missing["codec_tag_string"]
        self.assertEqual(video.header_probe_issue(json.dumps(doc | {"streams": [missing]}), "mp4", "mov"), "shape")

    def test_mov_header_checks_the_same_reopened_fixture(self):
        report = json.dumps({"streams": [{"index": 0, "codec_type": "video", "codec_name": "mpeg4",
                                         "codec_tag_string": "mp4v", "width": 0, "height": 0,
                                         "disposition": {"attached_pic": 0}}],
                             "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"}})

        def probe(_args, **kwargs):
            kwargs["stdin"].read()
            return report

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            command, fixture = root / "ffprobe", root / "synthetic.mp4"
            command.write_bytes(b"synthetic command")
            fixture.write_bytes(self.mov_fixture())
            with patch.object(video, "run", side_effect=probe):
                self.assertEqual(video.probe_header_fixture(command, fixture, "mp4", "mov"), "stsd")
                fixture.write_bytes(self.mov_fixture(local=False))
                with self.assertRaises(video.StageFailure) as error:
                    video.probe_header_fixture(command, fixture, "mp4", "mov")
                self.assertEqual(str(error.exception), "synthetic-mp4-header-dref")
        for reason in ("container", "stsd", "dref", "size"):
            self.assertIn("synthetic-mp4-header-" + reason, video.FAILURE_CODES)
        self.assertNotIn("synthetic-mp4-header-private", video.FAILURE_CODES)



    # OpenAI-Codex_ProbeOutputAF: Verify the complete cross-method order for every fixture.
    def test_smoke_runs_both_probe_rounds_in_order(self):
        with patch.object(video, "synthetic_ivf", return_value=Path("unused")), \
             patch.object(video, "encode_fixture") as encode, \
             patch.object(video, "probe_fixture") as decoded, \
             patch.object(video, "probe_header_fixture", return_value="header") as header, \
             patch.object(video, "decode_fixture") as decode, patch("builtins.print") as output:
            trace = Mock()
            for operation, name in ((encode, "encode"), (decoded, "probe"),
                                    (header, "header"), (decode, "decode")):
                trace.attach_mock(operation, name)
            video.smoke(Path("ffmpeg"), Path("ffprobe"), Path("work"))
            expected = []
            for index, (extension, demuxer, muxer, codec) in enumerate(video.SYNTHETIC_CASES):
                fixture = Path("work") / ("synthetic." + extension)
                rgb = Path("work") / ("synthetic-" + extension + ".rgb")
                self.assertEqual(decoded.call_args_list[index].args, (Path("ffprobe"), fixture, demuxer, codec))
                self.assertEqual(header.call_args_list[index].args, (Path("ffprobe"), fixture, extension, demuxer))
                expected.extend((
                    call.encode(Path("ffmpeg"), fixture, Path("unused"), extension, muxer, codec),
                    call.probe(Path("ffprobe"), fixture, demuxer, codec),
                    call.header(Path("ffprobe"), fixture, extension, demuxer),
                    call.decode(Path("ffmpeg"), fixture, rgb, demuxer),
                ))
            for operation in (encode, decoded, header, decode):
                self.assertEqual(operation.call_count, 5)
            self.assertEqual(trace.mock_calls, expected)
            output.assert_called_once_with("VIDEO_SYNTHETIC_OK containers=mp4,mov,mkv,avi,webm protocol=fd", flush=True)



    # OpenAI-Codex_HeaderTraceAH: Only verified MOV sample tables emit the fixed marker.
    def test_smoke_reports_only_verified_mov_tables(self):
        def header_result(_ffprobe, _fixture, extension, _demuxer):
            return "stsd" if extension in ("mp4", "mov") else "header"

        with patch.object(video, "synthetic_ivf", return_value=Path("unused")), \
             patch.object(video, "encode_fixture") as encode, \
             patch.object(video, "probe_fixture") as decoded, \
             patch.object(video, "probe_header_fixture", side_effect=header_result) as header, \
             patch.object(video, "decode_fixture") as decode, patch("builtins.print") as output:
            video.smoke(Path("ffmpeg"), Path("ffprobe"), Path("work"))
            self.assertEqual(output.call_args_list, [
                call("VIDEO_SYNTHETIC_MOV_STSD_OK container=mp4", flush=True),
                call("VIDEO_SYNTHETIC_MOV_STSD_OK container=mov", flush=True),
                call("VIDEO_SYNTHETIC_OK containers=mp4,mov,mkv,avi,webm protocol=fd", flush=True),
            ])
            for operation in (encode, decoded, header, decode):
                self.assertEqual(operation.call_count, 5)

    def test_smoke_rejects_header_failure_without_success_output(self):
        failure = video.StageFailure("synthetic-mp4-header-dref")
        with patch.object(video, "synthetic_ivf", return_value=Path("unused")), \
             patch.object(video, "encode_fixture"), patch.object(video, "probe_fixture"), \
             patch.object(video, "probe_header_fixture", side_effect=failure), \
             patch.object(video, "decode_fixture") as decode, patch("builtins.print") as output:
            with self.assertRaises(video.StageFailure) as error:
                video.smoke(Path("ffmpeg"), Path("ffprobe"), Path("work"))
            self.assertIs(error.exception, failure)
            decode.assert_not_called()
            output.assert_not_called()

    def test_component_list_parsing(self):
        report = " D  mov,mp4,m4a QuickTime\n V....D h264 decoder\n ... testsrc source\n"
        self.assertEqual(video.capability_names(report), {"mov", "mp4", "m4a", "h264", "testsrc"})

    def test_pins_and_build_flags(self):
        self.assertEqual(video.VERSION, "8.0.4")
        self.assertEqual(video.SOURCE_SHA256, "4ac09a40b68b0d5328c195b264ed92021d821bfc26dfba80c3be25c47aec2e3a")
        self.assertRegex(video.SIGNING_FINGERPRINT, r"^[0-9A-F]{40}$")
        for flag in ("--disable-network", "--disable-gpl", "--disable-nonfree",
                     "--disable-autodetect", "--disable-shared", "--enable-static",
                     "--enable-protocol=file,pipe,fd", "--enable-indev=lavfi"):
            self.assertIn(flag, video.CONFIG)
        self.assertFalse(any("enable-gpl" in flag or "enable-nonfree" in flag for flag in video.CONFIG))
        self.assertTrue(video.official_url(video.SOURCE_URL))
        for url in ("http://ffmpeg.org/releases/" + video.ARCHIVE,
                    "https://example.org/releases/" + video.ARCHIVE,
                    video.SOURCE_URL + "?other=1"):
            self.assertFalse(video.official_url(url))

    def test_unpinned_build_is_blocked_before_io(self):
        with patch.object(video, "SOURCE_SHA256", None), \
             patch.object(video, "hosted_context") as context, self.assertRaises(ValueError):
            video.main()
        context.assert_not_called()

    def test_synthetic_container_contract(self):
        self.assertEqual(tuple(case[0] for case in video.SYNTHETIC_CASES),
                         ("mp4", "mov", "mkv", "avi", "webm"))
        self.assertEqual(video.SYNTHETIC_CASES[-1], ("webm", "matroska", "webm", "vp8"))

    def test_webp_vp8_framing(self):
        # Synthetic framing only; the hosted smoke test decodes a real Pillow frame.
        frame = b"\x10\x00\x00\x9d\x01\x2a\x40\x00\x30\x00"
        chunk = b"VP8 " + len(frame).to_bytes(4, "little") + frame
        webp = b"RIFF" + (len(chunk) + 4).to_bytes(4, "little") + b"WEBP" + chunk
        self.assertEqual(video.webp_vp8(webp), frame)
        for bad in (webp[:-1], webp.replace(b"VP8 ", b"VP8L"),
                    webp.replace(b"\x40\x00", b"\x41\x00"), webp + b"\x00"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                video.webp_vp8(bad)

    def test_windows_toolchain_requires_fixed_runner_location(self):
        with patch.dict(video.os.environ, {"RUNNER_TEMP": "unused", "SHADOWPLAYER_MSYS2": "other"}, clear=True):
            with self.assertRaises(ValueError):
                video.windows_toolchain()

    def test_tail_moov_requires_valid_trailing_atom(self):
        mdat = b"\x00\x00\x00\x09mdatX"
        moov = b"\x00\x00\x00\x08moov"
        self.assertTrue(video.tail_moov(mdat + moov))
        self.assertFalse(video.tail_moov(moov + mdat))
        self.assertFalse(video.tail_moov(mdat + moov[:-1]))
        self.assertFalse(video.tail_moov(b"\x00\x00\x00\x00mdat" + moov))

    def test_pillow_pin_matches_product_requirements(self):
        root = Path(__file__).resolve().parents[2]
        requirements = (root / "packaging/windows/beta/requirements-build.txt").read_text(encoding="utf-8")
        pins = [line.split()[0] for line in requirements.splitlines() if line.startswith("pillow==")]
        self.assertEqual(pins, ["pillow==" + video.PILLOW_VERSION])

    def test_fixed_diagnostics_do_not_expose_untrusted_values(self):
        self.assertEqual(str(video.StageFailure("untrusted /path")), "internal")
        self.assertEqual(str(video.StageFailure("synthetic-webm-decode")), "synthetic-webm-decode")
        self.assertEqual(str(video.StageFailure("synthetic-other-decode")), "internal")
        with self.assertRaises(video.StageFailure) as failure:
            video.check("ffprobe-license", False)
        self.assertEqual(str(failure.exception), "ffprobe-license")

    def test_fixture_encoder_diagnostics(self):
        for response, code in (("location", "fixture-pillow-location"),
                               ("version", "fixture-pillow-version"), ("webp", "fixture-pillow-webp"),
                               ("untrusted output", "fixture-pillow-import")):
            with self.subTest(code=code), patch.object(video, "run", return_value=response):
                with self.assertRaises(video.StageFailure) as failure:
                    video.check_fixture_encoder("win32")
                self.assertEqual(str(failure.exception), code)
        with patch.object(video, "run", return_value="ok") as invoke:
            video.check_fixture_encoder("linux")
            self.assertEqual(invoke.call_args.args[0][0], "/usr/bin/python3")

    def test_configure_failure_is_separate_from_make(self):
        def fail_configure(args, **kwargs):
            if "./configure" in args:
                raise video.subprocess.CalledProcessError(1, args, stderr="untrusted")
            return "x86_64-linux-gnu\n"

        with patch.object(video, "run", side_effect=fail_configure) as invoke:
            with self.assertRaises(video.StageFailure) as failure:
                video.compile_tools(Path("unused"), "linux")
            self.assertEqual(str(failure.exception), "linux-configure")
            self.assertEqual(invoke.call_count, 2)

    def test_stage_diagnostics_are_fixed(self):
        def fail():
            raise OSError("untrusted path or stderr")

        with self.assertRaises(video.StageFailure) as failure:
            video.stage("source-fetch", fail)
        self.assertEqual(failure.exception.args, ("source-fetch",))

    def test_preflight_verifies_before_reporting_and_checks_tools_last(self):
        events = []
        with patch.object(video, "hosted_context", return_value=(Path("unused"), "linux")), \
             patch.object(Path, "mkdir"), patch.object(video, "fetch"), \
             patch.object(video, "trusted_gpg", return_value="gpg"), \
             patch.object(video, "toolchain_availability"), \
             patch.object(video, "verify_signature", side_effect=lambda *args: events.append("signature")), \
             patch.object(video, "digest", side_effect=lambda *args: events.append("digest") or "a" * 64), \
             patch("builtins.print"), \
             patch.object(video, "check_toolchain", side_effect=lambda *args: events.append("toolchain")), \
             patch.object(video, "extract_source") as extract, patch.object(video, "compile_tools") as compile_tools:
            video.preflight()
        self.assertEqual(events, ["signature", "digest", "toolchain"])
        extract.assert_not_called()
        compile_tools.assert_not_called()

    def test_signature_requires_pinned_validsig(self):
        fingerprint = video.SIGNING_FINGERPRINT.encode("ascii")
        valid = (b"[GNUPG:] GOODSIG 1234 synthetic\n[GNUPG:] VALIDSIG " + fingerprint +
                 b" 2026-01-01 10 0 4 0 1 8 00 " + fingerprint + b"\n")
        self.assertEqual(video.signature_state(valid, 100), "valid")
        self.assertEqual(video.signature_state(valid + valid, 100), "invalid")
        self.assertEqual(video.signature_state(valid.replace(fingerprint, b"A" * 40), 100), "invalid")
        for tag, state in ((b"REVKEYSIG", "revoked"), (b"EXPKEYSIG", "expired"),
                           (b"BADSIG", "bad-signature")):
            self.assertEqual(video.signature_state(valid + b"[GNUPG:] " + tag + b" 1234\n", 100), state)
        self.assertEqual(video.signature_state(valid.replace(b"10 0 4", b"10 50 4"), 100), "invalid")

    def test_primary_key_requires_one_live_pinned_key(self):
        fingerprint = video.SIGNING_FINGERPRINT.encode("ascii")
        listing = b"pub:-:4096:1:ABC:1:0::::::\nfpr:::::::::" + fingerprint + b":\n"
        self.assertTrue(video.primary_key_valid(listing, 100))
        self.assertFalse(video.primary_key_valid(listing + listing, 100))
        self.assertFalse(video.primary_key_valid(listing.replace(b"pub:-", b"pub:r"), 100))
        self.assertFalse(video.primary_key_valid(listing.replace(b":1:0:", b":1:50:"), 100))

    def test_gpg_diagnostics_do_not_expose_output(self):
        result = video.subprocess.CompletedProcess([], 2, b"untrusted output")
        with patch.object(video.subprocess, "run", return_value=result) as invoke:
            with self.assertRaises(video.StageFailure) as failure:
                video.gpg_call("gpg", [], Path("."), "signature-import")
        self.assertEqual(failure.exception.args, ("signature-import-exit-2",))
        self.assertEqual(invoke.call_args.kwargs["stderr"], video.subprocess.DEVNULL)
        self.assertNotIn("untrusted", str(failure.exception))

    def test_extract_regular_and_reject_traversal_and_links(self):
        def archive_at(path, name, kind):
            with tarfile.open(path, "w:xz") as archive:
                item = tarfile.TarInfo(name)
                item.type = kind
                if kind == tarfile.REGTYPE:
                    data = b"configure"
                    item.size = len(data)
                    archive.addfile(item, io.BytesIO(data))
                else:
                    item.linkname = "../../outside"
                    archive.addfile(item)

        root = "ffmpeg-" + video.VERSION
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            good = temp / "good.tar.xz"
            archive_at(good, root + "/configure", tarfile.REGTYPE)
            extracted = video.extract_source(good, temp / "good")
            self.assertEqual((extracted / "configure").read_bytes(), b"configure")
            for index, (name, kind) in enumerate(((root + "/../outside", tarfile.REGTYPE),
                                                   (root + "/link", tarfile.SYMTYPE),
                                                   (root + "/link", tarfile.LNKTYPE),
                                                   ("other/configure", tarfile.REGTYPE))):
                bad = temp / f"bad-{index}.tar.xz"
                archive_at(bad, name, kind)
                with self.subTest(name=name, kind=kind), self.assertRaises(ValueError):
                    video.extract_source(bad, temp / f"bad-{index}")

    def test_digest_and_exclusive_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            source, output = temp / "source", temp / "output"
            source.write_bytes(b"synthetic")
            video.copy_exclusive(source, output)
            self.assertEqual(video.digest(output), hashlib.sha256(b"synthetic").hexdigest())
            with self.assertRaises(FileExistsError):
                video.copy_exclusive(source, output)

    def test_nonhosted_context_is_rejected(self):
        with patch.dict(video.os.environ, {"GITHUB_ACTIONS": "false"}, clear=True):
            with self.assertRaises(ValueError):
                video.hosted_context()

    def test_protocol_and_configuration_rejections(self):
        def output(args, **kwargs):
            flag = args[-1]
            if flag == "-version":
                return "ffmpeg version " + video.VERSION + "\n"
            if flag == "-buildconf":
                return " ".join(("--disable-network", "--disable-autodetect", "--disable-gpl",
                                 "--disable-nonfree", "--disable-shared"))
            if flag == "-L":
                return LGPL_TEXT
            return "  file\n  pipe\n  fd\n  https\n"

        def windows_output(args, **kwargs):
            if "-p" in args:
                return "    DLL Name: kernel32.dll\n"
            return output(args, **kwargs)

        with patch.object(video, "windows_toolchain", return_value={"objdump": Path("objdump.exe")}), \
             patch.object(video, "run", side_effect=windows_output):
            with self.assertRaises(video.StageFailure) as failure:
                video.verify_binary(Path("ffmpeg.exe"), "win32")
            self.assertEqual(str(failure.exception), "ffmpeg-protocols")


if __name__ == "__main__":
    unittest.main()
