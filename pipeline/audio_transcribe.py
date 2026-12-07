"""Discover and transcribe podcast audio; never treat show notes as speech."""

import argparse
import html
import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path


def discover(episode_url):
    request = urllib.request.Request(episode_url, headers={"User-Agent": "Mozilla/5.0"})
    page = urllib.request.urlopen(request, timeout=30).read().decode("utf-8")
    match = re.search(r'<meta property="og:audio" content="([^"]+)"', page)
    if not match:
        raise ValueError("No audio enclosure on episode page")
    title = re.search(r'<meta property="og:title" content="([^"]+)"', page)
    return {"episode_url": episode_url, "audio_url": html.unescape(match.group(1)),
            "title": html.unescape(title.group(1)) if title else ""}


def download(url, path):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    temporary = path.with_suffix(path.suffix + '.part')
    with urllib.request.urlopen(request, timeout=90) as response, temporary.open("wb") as output:
        if not response.headers.get("Content-Type", "").startswith("audio/"):
            raise ValueError("Enclosure did not return audio")
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
        expected = response.headers.get('Content-Length')
        received = output.tell()
        if not received or (expected and received != int(expected)):
            raise ValueError('Incomplete audio download')
    os.replace(temporary, path)


def transcribe(info, audio, output, model_name='small'):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device='cpu', compute_type='int8', cpu_threads=4)
    segments, metadata = model.transcribe(str(audio), language='zh', beam_size=5,
                                         vad_filter=True, condition_on_previous_text=False)
    rows = [{'start': round(s.start, 2), 'end': round(s.end, 2), 'text': s.text.strip()} for s in segments]
    if not rows:
        raise ValueError('No speech segments transcribed')
    info.update(model=model_name, language=metadata.language, status='machine_transcript_unreviewed',
                audio_duration_seconds=round(metadata.duration, 2),
                audio_sha256=hashlib.sha256(audio.read_bytes()).hexdigest(), segments=rows)
    temporary = output.with_suffix(output.suffix + '.tmp')
    temporary.write_text(json.dumps(info, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, output)
    return info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("episode_url")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default="small")
    args = parser.parse_args()
    info = discover(args.episode_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    audio = args.output.with_suffix(".m4a")
    if not audio.exists():
        download(info["audio_url"], audio)
    transcribe(info, audio, args.output, args.model)
    print(f"Wrote {len(info['segments'])} segments to {args.output}")


if __name__ == "__main__":
    main()
