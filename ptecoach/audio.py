import math
import shutil
import wave
from pathlib import Path
from urllib.parse import urlparse

import av
import numpy as np
import requests

MAX_BYTES = 100 * 1024 * 1024
MAX_SECONDS = 600
SAMPLE_RATE = 16000


def import_audio(source, folder, progress):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    parsed = urlparse(source)
    if parsed.scheme in ("http", "https"):
        if parsed.username or parsed.password:
            raise ValueError("请使用不包含用户名或密码的音频地址。")
        target = folder / "original.audio"
        size = 0
        try:
            with requests.get(source, stream=True, timeout=(15, 30)) as response:
                response.raise_for_status()
                if int(response.headers.get("Content-Length", 0)) > MAX_BYTES:
                    raise ValueError("音频超过 100 MB 上限。")
                total = int(response.headers.get("Content-Length", 0))
                with target.open("wb") as output:
                    for chunk in response.iter_content(256 * 1024):
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise ValueError("音频超过 100 MB 上限。")
                        output.write(chunk)
                        progress("下载音频", f"{size / 1e6:.1f} MB", size / total if total else None)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        name = Path(parsed.path).name or "网络音频"
    else:
        path = Path(source)
        if not path.is_file():
            raise ValueError("找不到音频文件。")
        if path.suffix.lower() not in (".wav", ".mp3"):
            raise ValueError("请选择 WAV 或 MP3 文件。")
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("音频超过 100 MB 上限。")
        name = path.name
        target = folder / ("original" + path.suffix.lower())
        shutil.copy2(path, target)
    progress("解码音频", name, None)
    samples, metadata = decode(target)
    # Normalized playback also avoids external codec dependencies in Qt.
    wav_path = folder / "analysis.wav"
    with wave.open(str(wav_path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    metadata.update({"name": name, "original_path": str(target), "playback_path": str(wav_path)})
    return samples, metadata


def decode(path):
    frames = []
    count = 0
    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise ValueError("文件不包含可解码的音轨。")
            stream = container.streams.audio[0]
            codec = stream.codec_context.name
            if not (codec.startswith("pcm_") or codec.startswith("mp3")):
                raise ValueError("仅支持 PCM WAV 和 MP3 音频。")
            original_rate = stream.codec_context.sample_rate
            channels = stream.codec_context.channels
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(stream):
                for converted in resampler.resample(frame):
                    values = converted.to_ndarray().reshape(-1)
                    count += len(values)
                    if count > MAX_SECONDS * SAMPLE_RATE:
                        raise ValueError("音频超过 10 分钟上限。")
                    frames.append(values)
            for converted in resampler.resample(None):
                frames.append(converted.to_ndarray().reshape(-1))
    except (av.error.FFmpegError, EOFError) as error:
        raise ValueError("音频损坏或格式不受支持，无法解码。") from error
    if not frames:
        raise ValueError("音频没有可用采样。")
    samples = np.concatenate(frames).astype(np.float32)
    if len(samples) > MAX_SECONDS * SAMPLE_RATE:
        raise ValueError("音频超过 10 分钟上限。")
    if not np.isfinite(samples).all():
        raise ValueError("音频包含无效采样。")
    return samples, {"duration": len(samples) / SAMPLE_RATE, "sample_rate": SAMPLE_RATE,
                     "original_sample_rate": original_rate, "original_channels": channels, "codec": codec}


def quality(samples):
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    return {
        "rms_dbfs": round(20 * math.log10(max(rms, 1e-10)), 2),
        "peak": round(float(np.max(np.abs(samples))), 5),
        "clipping_ratio": round(float(np.mean(np.abs(samples) >= 0.999)), 6),
        "duration": len(samples) / SAMPLE_RATE,
    }


def waveform(samples, points=1600):
    step = max(1, math.ceil(len(samples) / points))
    return [{"t": round(i / SAMPLE_RATE, 3), "lo": round(float(np.min(samples[i:i + step])), 4),
             "hi": round(float(np.max(samples[i:i + step])), 4)}
            for i in range(0, len(samples), step)]


def pitch_trace(samples):
    """Autocorrelation F0 evidence only. Unvoiced/uncertain frames are omitted."""
    result = []
    for start in range(0, len(samples) - 640, 320):
        frame = samples[start:start + 640].astype(np.float64)
        rms = float(np.sqrt(np.mean(frame ** 2)))
        if rms < 0.008:
            continue
        frame = (frame - frame.mean()) * np.hanning(len(frame))
        correlation = np.correlate(frame, frame, "full")[len(frame) - 1:]
        low, high = 32, 267  # 60–500 Hz
        lag = low + int(np.argmax(correlation[low:high]))
        strength = correlation[lag] / max(correlation[0], 1e-10)
        if strength >= 0.6:
            result.append({"t": round((start + 320) / SAMPLE_RATE, 3),
                           "hz": round(SAMPLE_RATE / lag, 1), "energy": round(rms, 4)})
    return result


def pcm_to_int16(raw, sample_format, channels):
    """Convert supported Qt PCM types, preserving channels and frame integrity."""
    dtypes = {"Int16": "<i2", "Int32": "<i4", "Float": "<f4", "UInt8": "u1"}
    dtype = np.dtype(dtypes[sample_format])
    frame_bytes = dtype.itemsize * channels
    raw = raw[:len(raw) // frame_bytes * frame_bytes]
    values = np.frombuffer(raw, dtype=dtype)
    if sample_format == "Int16":
        return values.astype("<i2").tobytes()
    if sample_format == "Float":
        values = np.nan_to_num(values, nan=0, posinf=1, neginf=-1)
    elif sample_format == "Int32":
        values = values.astype(np.float64) / 2147483648
    else:
        values = (values.astype(np.float64) - 128) / 128
    return (np.clip(values, -1, 32767 / 32768) * 32768).astype("<i2").tobytes()

