"""Explicit paid live STT check using a user-supplied synthetic audio file."""
import argparse
import asyncio
from pathlib import Path
from app.services import ai_routes, attachments, llm


async def run(path):
    if not llm.configured():
        print('Set POLZA_API_KEY and AI_SYNTHETIC_ONLY_ACK=true in .env')
        return 2
    mime = {'.wav':'audio/wav', '.mp3':'audio/mpeg', '.m4a':'audio/mp4', '.mp4':'audio/mp4',
            '.ogg':'audio/ogg', '.webm':'audio/webm', '.flac':'audio/flac'}.get(path.suffix.lower())
    if not path.is_file() or not mime or not 0 < path.stat().st_size <= attachments.LIMITS['voice']:
        print('Use a nonempty supported audio file under 5 MiB.'); return 2
    routes = ai_routes.voice_models()
    if not routes:
        print('STT disabled.'); return 2
    data = path.read_bytes()
    for i, model in enumerate(routes):
        try:
            result = await attachments.transcribe(data, mime, model=model)
        except attachments.VoiceError as error:
            print(f'{model}: {error}')
            if error.allow_fallback and i + 1 < len(routes): continue
            return 1
        print(f'{model}: OK\n{result["text"]}')
        return 0
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--live', action='store_true', help='Authorize real API calls and potential charges; synthetic audio only')
    args = parser.parse_args()
    if not args.live: parser.error('Use --live only with synthetic audio; API charges may apply.')
    return asyncio.run(run(args.file))


if __name__ == '__main__':
    raise SystemExit(main())
