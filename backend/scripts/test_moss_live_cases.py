# -*- coding: utf-8 -*-
"""Real End-to-End API Test Harness for MOSS-Live (wss://api.mosi.cn/v1/realtime).

Uses a continuous full-duplex 16kHz PCM16 feeder (matching real microphone streaming:
always emits 100ms silence frames between utterances so MOSS-Live's duplex clock never stalls).
Saves all measured latencies, transcripts, tool traces, and barge-in timings to:
  backend/uploads/moss_live/live_test_report.json
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import websockets

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from services import moss_live as ml  # noqa: E402

OUT_PATH = BACKEND / "uploads" / "moss_live" / "live_test_report.json"
OUT_PATH.parent.mkdir(parents=True, exist_ok=True)


def synthesize_pcm16_16k(text: str) -> bytes:
    """Synthesize real Chinese speech to 16kHz mono PCM S16LE using Windows System.Speech."""
    with tempfile.TemporaryDirectory() as td:
        wav_path = Path(td) / "utt.wav"
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$zh = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'zh*' } | Select-Object -First 1; "
            "if ($zh) { $s.SelectVoice($zh.VoiceInfo.Name) }; "
            "$s.Rate = 1; "
            f"$s.SetOutputToWaveFile('{str(wav_path)}'); "
            f"$s.Speak('{text.replace(chr(39), '')}'); "
            "$s.Dispose();"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
        with wave.open(str(wav_path), "rb") as wf:
            nch = wf.getnchannels()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16)
        if nch > 1:
            arr = arr.reshape(-1, nch).mean(axis=1).astype(np.int16)
        if sr != 16000:
            n_out = int(round(len(arr) * 16000.0 / sr))
            x_old = np.linspace(0, 1, len(arr), endpoint=False)
            x_new = np.linspace(0, 1, n_out, endpoint=False)
            arr = np.interp(x_new, x_old, arr.astype(np.float32)).astype(np.int16)
        return arr.tobytes()


class DuplexMicFeeder:
    """Continuous 100ms 16kHz PCM16 feeder: streams queued utterances or silence continuously."""

    def __init__(self, ws, chunk_ms: int = 100):
        self.ws = ws
        self.chunk_ms = chunk_ms
        self.chunk_bytes = int(16000 * 2 * (chunk_ms / 1000.0))
        self.silence = b"\x00" * self.chunk_bytes
        self.queue: asyncio.Queue[tuple[bytes, asyncio.Future | None]] = asyncio.Queue()
        self._stop = False
        self._task: asyncio.Task | None = None

    def start(self):
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        self._stop = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def speak(self, pcm: bytes) -> float:
        """Enqueue utterance and await exact timestamp when its last audio chunk is sent."""
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        await self.queue.put((pcm, fut))
        return await fut

    async def _loop(self):
        buf = bytearray()
        active_fut: asyncio.Future | None = None
        while not self._stop:
            if not buf:
                try:
                    pcm, active_fut = self.queue.get_nowait()
                    buf.extend(pcm)
                except asyncio.QueueEmpty:
                    pass
            if buf:
                chunk = bytes(buf[: self.chunk_bytes])
                del buf[: self.chunk_bytes]
                if len(chunk) < self.chunk_bytes:
                    chunk += b"\x00" * (self.chunk_bytes - len(chunk))
                await self.ws.send(chunk)
                if not buf and active_fut and not active_fut.done():
                    active_fut.set_result(time.perf_counter())
                    active_fut = None
            else:
                await self.ws.send(self.silence)
            await asyncio.sleep(self.chunk_ms / 1000.0)


async def run_all_cases() -> dict:
    api_key = ml.get_api_key()
    if not api_key:
        raise RuntimeError("MOSS_API_KEY not configured")
    model = os.getenv("MOSS_LIVE_MODEL") or "moss-live-1.0"
    url = ml.get_ws_url(model=model)
    headers = {"Authorization": f"Bearer {api_key}"}

    cases = []

    # ---------------- CASE 1 ----------------
    print("=== Case 1: Protocol Handshake, Tools, Voice & Video Codec ===", flush=True)
    c1 = await ml._async_test_connection(model=model, enable_tools=True, negotiate_video=True)
    c1_summary = (
        f"总耗时 {c1['totalMs']}ms | "
        + " / ".join(f"{s['step']}={s['ms']}ms" for s in c1["steps"])
    )
    cases.append({
        "id": "Case 1",
        "name": "WSS握手、工具注册、音色切换与视频编码协商",
        "passed": c1["ok"],
        "metrics": c1,
        "summary": c1_summary,
    })
    print("  Case 1:", c1_summary, flush=True)

    print("Synthesizing 16kHz Chinese utterances...", flush=True)
    utt_c2 = synthesize_pcm16_16k("请用两句话介绍一下海上平台烟火视觉监测最怕遇到什么天气干扰？")
    utt_c3a = synthesize_pcm16_16k("小虎，帮我查一下海上平台现在部署了哪些烟火检测模型，并告诉我哪个最准。")
    utt_c3b = synthesize_pcm16_16k("好的，请帮我用F4模型在浓海雾下跑一下工厂火灾视频检测，看看有没有火险。")
    utt_c4a = synthesize_pcm16_16k("请详细给我讲一下海上平台防爆边缘三区协同架构的每一个步骤，尽量讲完整一点。")
    utt_c4b = synthesize_pcm16_16k("等一下先别说了，直接告诉我一加一等于几，一句话回答就行。")

    # ---------------- CASE 2: Full-Duplex Voice Q&A ----------------
    print("=== Case 2: Full-Duplex Voice Q&A (Continuous Duplex Mic) ===", flush=True)
    async with websockets.connect(url, additional_headers=headers, open_timeout=15, ping_interval=None) as ws:
        await ws.send(json.dumps({"action": "attach_session", "session_id": None}))
        while json.loads(await ws.recv()).get("action") != "session_attached":
            pass
        await ws.send(json.dumps({
            "action": "session.update",
            "session": {"persona": ml.DEFAULT_PERSONA, "instructions": ml.DEFAULT_INSTRUCTIONS},
        }, ensure_ascii=False))
        while json.loads(await ws.recv()).get("action") != "session.updated":
            pass
        await ws.send(json.dumps({"action": "mic_state", "enabled": True}))

        feeder = DuplexMicFeeder(ws)
        feeder.start()

        in_text = ""
        out_turns = []
        cur_out = ""
        t_first_txt = None
        t_first_aud = None
        t_speech_end_ref = [None]
        audio_bytes = 0
        done_flag = asyncio.Event()
        last_ctx = None

        async def receiver_c2():
            nonlocal in_text, cur_out, t_first_txt, t_first_aud, audio_bytes, last_ctx
            async for raw in ws:
                if isinstance(raw, bytes):
                    audio_bytes += len(raw)
                    if t_first_aud is None and t_speech_end_ref[0] is not None:
                        t_first_aud = time.perf_counter()
                    if last_ctx:
                        await ws.send(json.dumps({
                            "action": "playback.chunk.completed",
                            "run_id": last_ctx.get("run_id"),
                            "turn_id": last_ctx.get("turn_id"),
                            "chunk_id": last_ctx.get("chunk_id"),
                        }))
                    continue
                msg = json.loads(raw)
                act = msg.get("action")
                d = msg.get("data") or {}
                if act in ("input.transcript.updated", "input.transcript.done"):
                    in_text = d.get("text") or in_text
                elif act in ("output.transcript.updated", "output.transcript.done"):
                    txt = d.get("text") or ""
                    if txt:
                        if t_first_txt is None and t_speech_end_ref[0] is not None:
                            t_first_txt = time.perf_counter()
                        cur_out = txt
                elif act == "response.audio.context":
                    last_ctx = d
                elif act == "response.audio.done":
                    await ws.send(json.dumps({
                        "action": "playback.completed",
                        "run_id": d.get("run_id"),
                        "turn_id": d.get("turn_id"),
                    }))
                elif act == "response.ended":
                    if cur_out:
                        out_turns.append(cur_out)
                        cur_out = ""
                    # Only finish once speech ended and we got a substantive answer (ignore tiny backchannels)
                    joined = "".join(out_turns)
                    if t_speech_end_ref[0] is not None and len(joined) >= 10:
                        done_flag.set()
                        break

        rtask = asyncio.create_task(receiver_c2())
        t_end = await feeder.speak(utt_c2)
        t_speech_end_ref[0] = t_end
        try:
            await asyncio.wait_for(done_flag.wait(), timeout=28.0)
        except asyncio.TimeoutError:
            if cur_out:
                out_turns.append(cur_out)
        await feeder.stop()
        rtask.cancel()

        out_text = " ".join(out_turns).strip()
        ttft = round((t_first_txt - t_end) * 1000.0, 1) if t_first_txt else None
        ttfa = round((t_first_aud - t_end) * 1000.0, 1) if t_first_aud else None
        aud_sec = round(audio_bytes / (48000.0 * 2.0), 2)
        c2_ok = bool(len(out_text) >= 10 and audio_bytes > 0)
        c2_sum = f"识别「{in_text}」| TTFT={ttft}ms, TTFA={ttfa}ms, 输出48kHz语音 {aud_sec}s | 回复「{out_text}」"
        cases.append({
            "id": "Case 2",
            "name": "实时全双工语音对话（TTFT/TTFA与48kHz音频流）",
            "passed": c2_ok,
            "metrics": {
                "inputTranscript": in_text,
                "outputTranscript": out_text,
                "ttftMs": ttft,
                "ttfaMs": ttfa,
                "outputAudioSec": aud_sec,
                "outputAudioBytes": audio_bytes,
            },
            "summary": c2_sum,
        })
        print("  Case 2:", c2_sum, flush=True)

    # ---------------- CASE 3: Live Custom Sync + Async Tool Calling ----------------
    print("=== Case 3: Custom Sync & Async Platform Tool Calling ===", flush=True)
    # Pre-warm local F4 YOLO model in memory (mirrors warm Flask production server)
    from services import offshore_fire as of_svc
    of_svc._load_yolo_model("F4")
    async with websockets.connect(url, additional_headers=headers, open_timeout=15, ping_interval=None) as ws:
        await ws.send(json.dumps({"action": "attach_session", "session_id": None}))
        while json.loads(await ws.recv()).get("action") != "session_attached":
            pass
        await ws.send(json.dumps({
            "action": "session.update",
            "session": {
                "persona": ml.DEFAULT_PERSONA,
                "instructions": ml.DEFAULT_INSTRUCTIONS,
                "tools": ml.PLATFORM_TOOLS,
            },
        }, ensure_ascii=False))
        while json.loads(await ws.recv()).get("action") != "session.updated":
            pass
        await ws.send(json.dumps({"action": "mic_state", "enabled": True}))

        feeder = DuplexMicFeeder(ws)
        feeder.start()

        tool_traces = []
        handled = set()
        pending_cids = set()
        turn_texts = []
        cur_out = ""
        turn_done = asyncio.Event()
        last_ctx = None

        async def _run_tool(cid: str, tname: str, targs: str):
            print(f"    [Tool Call] {tname}({targs})", flush=True)
            res = await asyncio.to_thread(ml.execute_platform_tool, tname, targs)
            tool_traces.append(res)
            pending_cids.add(cid)
            await ws.send(json.dumps({
                "action": "conversation.item.create",
                "item": {
                    "type": "function_call_output",
                    "call_id": cid,
                    "output": json.dumps(res["result"], ensure_ascii=False),
                },
            }, ensure_ascii=False))

        async def receiver_c3():
            nonlocal cur_out, last_ctx
            async for raw in ws:
                if isinstance(raw, bytes):
                    if last_ctx:
                        await ws.send(json.dumps({
                            "action": "playback.chunk.completed",
                            "run_id": last_ctx.get("run_id"),
                            "turn_id": last_ctx.get("turn_id"),
                            "chunk_id": last_ctx.get("chunk_id"),
                        }))
                    continue
                msg = json.loads(raw)
                act = msg.get("action")
                d = msg.get("data") or {}
                if act == "response.audio.context":
                    last_ctx = d
                elif act == "response.function_call_arguments.done":
                    cid = d.get("call_id")
                    if cid and cid not in handled:
                        handled.add(cid)
                        asyncio.create_task(_run_tool(cid, d.get("name", ""), d.get("arguments", "{}")))
                elif act == "conversation.item.created":
                    cid = (d.get("item") or {}).get("call_id")
                    if cid and cid in pending_cids:
                        pending_cids.discard(cid)
                        await ws.send(json.dumps({
                            "action": "response.create",
                            "response": {"call_ids": [cid]},
                        }))
                elif act in ("output.transcript.updated", "output.transcript.done"):
                    cur_out = d.get("text") or cur_out
                elif act == "response.audio.done":
                    await ws.send(json.dumps({
                        "action": "playback.completed",
                        "run_id": d.get("run_id"),
                        "turn_id": d.get("turn_id"),
                    }))
                elif act == "response.ended":
                    if cur_out:
                        turn_texts.append(cur_out)
                        print(f"    [Assistant] {cur_out}", flush=True)
                        cur_out = ""
                    if not pending_cids:
                        turn_done.set()

        rtask = asyncio.create_task(receiver_c3())
        # Turn 1: sync tool query
        await feeder.speak(utt_c3a)
        try:
            await asyncio.wait_for(turn_done.wait(), timeout=25.0)
        except asyncio.TimeoutError:
            pass
        # Turn 2: async_query fire check
        turn_done.clear()
        await feeder.speak(utt_c3b)
        # Wait up to 65s for the async CPU fire check + MOSS-Live spoken report
        t_wait = time.perf_counter()
        while time.perf_counter() - t_wait < 65.0:
            if len(tool_traces) >= 2 and len(turn_texts) >= 2 and not pending_cids:
                await asyncio.sleep(2.0)
                break
            await asyncio.sleep(0.5)
        if cur_out:
            turn_texts.append(cur_out)
        await feeder.stop()
        rtask.cancel()

        c3_ok = len(tool_traces) >= 2 and len(turn_texts) >= 2
        c3_sum = (
            f"触发 {len(tool_traces)} 次真实平台工具（"
            + ", ".join(f"{x['tool']}:{x['elapsedMs']}ms" for x in tool_traces)
            + f"）| 完整语音播报 {len(turn_texts)} 轮"
        )
        cases.append({
            "id": "Case 3",
            "name": "语音驱动平台自定义工具（sync查询 + async_query异步火险检测）",
            "passed": c3_ok,
            "metrics": {
                "toolTraces": [{"tool": x["tool"], "arguments": x["arguments"], "elapsedMs": x["elapsedMs"]} for x in tool_traces],
                "assistantReplies": turn_texts,
            },
            "summary": c3_sum,
        })
        print("  Case 3:", c3_sum, flush=True)

    # ---------------- CASE 4: Full-Duplex Semantic Barge-In ----------------
    print("=== Case 4: Full-Duplex Semantic Barge-In ===", flush=True)
    async with websockets.connect(url, additional_headers=headers, open_timeout=15, ping_interval=None) as ws:
        await ws.send(json.dumps({"action": "attach_session", "session_id": None}))
        while json.loads(await ws.recv()).get("action") != "session_attached":
            pass
        await ws.send(json.dumps({
            "action": "session.update",
            "session": {"persona": ml.DEFAULT_PERSONA, "instructions": "回答问题时请分条详细展开。"},
        }, ensure_ascii=False))
        while json.loads(await ws.recv()).get("action") != "session.updated":
            pass
        await ws.send(json.dumps({"action": "mic_state", "enabled": True}))

        feeder = DuplexMicFeeder(ws)
        feeder.start()

        audio_started = asyncio.Event()
        interrupted_ev = asyncio.Event()
        second_done = asyncio.Event()
        t_barge_start = None
        t_stop_ev = None
        first_text = ""
        second_text = ""
        in_interrupt = False
        last_ctx = None

        async def receiver_c4():
            nonlocal t_stop_ev, first_text, second_text, in_interrupt, last_ctx
            async for raw in ws:
                if isinstance(raw, bytes):
                    audio_started.set()
                    if last_ctx and not in_interrupt:
                        await ws.send(json.dumps({
                            "action": "playback.chunk.completed",
                            "run_id": last_ctx.get("run_id"),
                            "turn_id": last_ctx.get("turn_id"),
                            "chunk_id": last_ctx.get("chunk_id"),
                        }))
                    continue
                msg = json.loads(raw)
                act = msg.get("action")
                d = msg.get("data") or {}
                if act == "response.audio.context":
                    last_ctx = d
                elif act == "response.audio.started":
                    audio_started.set()
                elif act in ("response.audio.stop", "response.interrupted"):
                    if t_stop_ev is None and t_barge_start is not None:
                        t_stop_ev = time.perf_counter()
                    if d.get("run_id"):
                        await ws.send(json.dumps({
                            "action": "playback.stopped",
                            "run_id": d.get("run_id"),
                            "turn_id": d.get("turn_id"),
                            "played_audio_ms": 900,
                        }))
                    in_interrupt = True
                    interrupted_ev.set()
                elif act in ("output.transcript.updated", "output.transcript.done"):
                    if not in_interrupt:
                        first_text = d.get("text") or first_text
                    else:
                        second_text = d.get("text") or second_text
                elif act == "response.audio.done" and in_interrupt:
                    await ws.send(json.dumps({
                        "action": "playback.completed",
                        "run_id": d.get("run_id"),
                        "turn_id": d.get("turn_id"),
                    }))
                elif act == "response.ended" and in_interrupt and second_text:
                    second_done.set()
                    break

        rtask = asyncio.create_task(receiver_c4())
        await feeder.speak(utt_c4a)
        try:
            await asyncio.wait_for(audio_started.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(1.2)
        t_barge_start = time.perf_counter()
        await feeder.speak(utt_c4b)
        try:
            await asyncio.wait_for(second_done.wait(), timeout=20.0)
        except asyncio.TimeoutError:
            pass
        await feeder.stop()
        rtask.cancel()

        barge_ms = round((t_stop_ev - t_barge_start) * 1000.0, 1) if (t_stop_ev and t_barge_start) else None
        c4_ok = bool(interrupted_ev.is_set() and second_text)
        c4_sum = f"语义打断={'成功' if interrupted_ev.is_set() else '未触发'} | 打断响应={barge_ms}ms | 打断前「{first_text[:30]}...」→ 切入新回复「{second_text}」"
        cases.append({
            "id": "Case 4",
            "name": "全双工语义打断与判停（Barge-In）",
            "passed": c4_ok,
            "metrics": {
                "interrupted": interrupted_ev.is_set(),
                "bargeInStopMs": barge_ms,
                "firstReplyBeforeInterrupt": first_text,
                "secondReplyAfterInterrupt": second_text,
            },
            "summary": c4_sum,
        })
        print("  Case 4:", c4_sum, flush=True)

    report = {
        "model": model,
        "endpoint": "wss://api.mosi.cn/v1/realtime",
        "testedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "passedCount": sum(1 for c in cases if c["passed"]),
        "totalCount": len(cases),
        "cases": cases,
    }
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL MOSS-LIVE CASES DONE ({report['passedCount']}/{report['totalCount']}) -> {OUT_PATH}", flush=True)
    return report


if __name__ == "__main__":
    asyncio.run(run_all_cases())
