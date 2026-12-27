# Multimodal intake

All upload endpoints require project write access. The existing local authentication
bypass is for development only. Obtain permission to send client media to Gemini.
Files and OCR results may contain sensitive information.

## Production storage

Production uses a private Vercel Blob store for file bytes and Neon PostgreSQL for
upload metadata and extracted parts. The browser requests a short-lived upload
authorization through the Next.js `/api/uploads/presign` route, uploads directly
to Blob, then asks the FastAPI backend to verify and process the object. This
avoids sending large media bodies through a Vercel Function, whose request-body
limit is lower than BriefReady's configured 100 MiB per-file limit. The Blob is
private; original and preview downloads are streamed by the authenticated API
after project access is checked. Blob OIDC is configured on the Vercel projects,
so no long-lived Blob write token is placed in browser code.

Local development retains the filesystem-backed upload path and its existing
`UPLOAD_ROOT` setting. A local filesystem is not durable when used by a
serverless deployment. Production upload status and extracted parts are stored
in PostgreSQL; media bytes remain in Blob across function replacements and
redeployments. The current Vercel Hobby Blob allowance is 1 GB stored and 10 GB
of transfer per month; exceeding the allowance pauses Blob service for the
remainder of the billing period rather than charging overage. Keep uploads
limited to consented project media and monitor usage.

1. POST binary bytes to `/api/v1/projects/{project_id}/uploads?filename=...`.
   The API streams up to 100 MiB per file into a generated private path.
2. Poll GET `/api/v1/projects/{project_id}/uploads/{id}` for status, errors and
   ordered parts. Append `/original` for an attachment download.
3. Send `source_text` and optional `excerpts` to the existing project analyses
   endpoint. Each excerpt contains an upload_id, zero-based index and reviewed
   text. The server resolves locations from stored metadata and rejects visual
   interpretations. Edited excerpts are marked as corrected. Quote verification
   validates the reviewed transcription, not the original pixels or spoken words.
4. Source media_refs store filename, format, SHA-256, upload ID, part index,
   kind, page or time where available, and half-open character ranges. Identical
   excerpts reuse a range. V4 handles further requirement matching and conflicts.
   Paraphrases can still require manual review.

## Processing limits

- Up to ten files per analysis, 500 excerpts and 20–30,000 combined characters.
  Clear excerpts to reduce input. Split long recordings or documents before upload.
- PDF text extraction uses pypdf. Only pages with no extracted text use Gemini
  OCR. Pages with a text header over a scan may need separate image upload.
  Limit 50 pages, 12 MB per OCR page. Images support PNG, JPG/JPEG and WebP
  up to 24 megapixels.
- Audio and video use the first audio stream. Decoding validates the stream before
  sending 16 kHz, mono, signed 16-bit PCM WAV chunks to Gemini. Temporary PCM
  occupies up to about 58 MB per active half-hour recording. The saved WAV fallback
  preview covers the first minute of audio-only files. It has the original's access
  controls. Never serve the upload directory statically.
- MP4, MOV, WebM, 3GP, 3G2 and MKV use the first non-cover video stream if present.
  Audio-only variants skip visual extraction. Sample about once a second
  with additional keyframe opportunities after 250 ms. Compare grayscale thumbnails
  and suppress consecutive duplicate observations. Silent video is supported.
  Very brief or subtle changes can be missed. Limits include 30 minutes, 120,000
  frames and 40 distinct sampled scenes. Codec support depends on PyAV.
- The frontend processes files sequentially. Each API process runs up to four
  background extractions. Jobs are in-process and can be interrupted by restart;
  retry interrupted jobs. Removing a selection does not delete stored files.
  Originals and status metadata remain until administratively removed. Production
  media bytes are durable in private Blob storage, but extraction jobs are not a
  durable queue and may need a user retry after a function interruption. Do not
  expose local upload directories as static files.

## Recording format matrix

These combinations were decoded on Windows with PyAV 18.1.1. Each test generates
encoded audio locally and mocks the transcription service. AMR tests use fixed
encoded frames. The tests do not certify every device or evaluate speech quality.

| Extensions | Container or bitstream | Tested audio |
| --- | --- | --- |
| ogg, oga, opus | Ogg | Opus (including variable bitrate), Vorbis |
| mp3, mp2 | MPEG audio | Layer III, Layer II |
| wav, wave | WAVE | 16/24-bit integer and float PCM |
| m4a, m4b, mp4, mov, 3gp, 3g2, 3ga | ISO BMFF / QuickTime family | AAC, ALAC |
| aac, adts | ADTS | AAC |
| webm, weba, mka, mkv | WebM / Matroska | Opus, AAC in MKV |
| amr, awb | AMR | narrowband and wideband |
| flac, wv, tta | native | FLAC, WavPack, True Audio |
| wma | ASF | WMA v1/v2 |
| aif, aiff, aifc, caf | AIFF / AIFC / CAF | PCM |
| au, snd | Sun AU | PCM, µ-law |
| ac3, eac3 | raw Dolby audio | AC-3, E-AC-3 |

The picker reads GET `/api/v1/upload-policy`. Lower the defaults with
`UPLOAD_MAX_MIB` (1–100) and `RECORDING_MAX_SECONDS` (1–1800) before server
startup. FFmpeg probes bytes without using the client filename as a path.
Only listed demuxers are allowed. Mismatched extensions across container families
are rejected. An unreliable MIME hint cannot override a successfully decoded file.
Samples above 192 kHz or with more than eight channels are rejected.
Protected files, incomplete downloads and proprietary codecs may not work.

Review timestamps against the recording. They are estimates relative to each
one-minute clip plus its offset. Speaker labels can restart between clips. Playback
gaps in edited recordings can affect alignment. Uncertain speech is omitted unless
explicitly verified. Editing it resets verification. Speaker labels never enter
the quoted text. Originals, codec, channel count, rate, time range and corrected
status remain linked through source metadata. The speaker labels and uncertainty
flags depend on the model, so review all speech including unflagged segments.

## Local restart and manual checks

Stop the previous BriefReady API in its own terminal. For the existing isolated
Windows test workspace only, run these commands from the inner backend directory.
Check that `var/manual-media-test.db` exists before launching. Keep local bypass
confined to loopback. For other deployments reuse the normal environment instead.

```powershell
$env:APP_ENV = 'development'
$env:LOCAL_AUTH_BYPASS = 'true'
$env:DATABASE_URL = 'sqlite:///./var/manual-media-test.db'
$env:UPLOAD_ROOT = 'var/manual-media-uploads'
$env:BACKEND_URL = 'http://127.0.0.1:8010'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

If the frontend needs restarting, run from the frontend directory in another terminal.

```powershell
$env:NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8010'
pnpm dev --hostname 127.0.0.1 --port 3000
```

1. Confirm the policy endpoint includes ogg. Open http://localhost:3000.
2. Add a WhatsApp OGG using Choose Files, then drag a second voice note and a PDF.
   Use consented material. Extract and review sends media to Gemini and uses quota.
3. Play a clip. Check a number, date and a language switch. Edit a segment,
   compare the original, verify any uncertain segment and submit the reviewed text.
4. Open a requirement's source and compare the timestamp and original download.
   Use Source → Add information to this project for a second recording.
5. Confirm a renamed non-audio file is rejected. Test audio-only WebM and MP4
   and a narrated video to check that only real video tracks produce frame OCR.

## Validation

Run `uv run pytest` in backend and `pnpm exec playwright test` in frontend.
Use PLAYWRIGHT_CHANNEL=chrome to select an installed Chrome. Automated tests
mock Gemini. To evaluate real accuracy, use consented samples with known
page text, spoken time codes and repeated screen states. Compare the review
screen and the final evidence links against each original before approving scope.
