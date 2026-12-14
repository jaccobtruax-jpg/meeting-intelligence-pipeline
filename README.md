# Meeting Intelligence Pipeline

**Live page: https://jaccobtruax-jpg.github.io/meeting-intelligence-pipeline/**

### Call recording → AI summary → coaching → CRM, end to end

This repo documents a complete working pipeline run on a real sales call: from the moment a meeting bot joins a booked meeting to the moment coaching feedback, next steps, and a MEDDPICC map land in the CRM deal record. Everything below was executed and verified against live APIs, not mocked.

## The flow

```
booked meeting (Google Meet)
  → meeting bot joins, records, captures AI summary
  → API pull: meeting detail + structured summary
  → transcription of the MP4 recording
  → coaching report (summary + verbatim grounding)
  → CRM push: next step, coaching note, MEDDPICC map
```

## Part 1. Meeting bot API access

Direct service hosts require a console session token:

| Host | Paths | Result |
|---|---|---|
| meeting-api.flashintel.ai | bot/setting, booked/* | 407 "Please login again" |
| call-api.flashintel.ai | call/contact | 407 "Please login again" |
| agent-api.flashintel.ai | callRecord/pageList | 407 "Please login again" |

The API gateway serves the same services with the API key under service prefixes:

| Gateway prefix | Service | Verified call |
|---|---|---|
| /meeting-svc | meetings | GET bot/setting returns live bot config |
| /callsvc | calls | GET call/contact?phone=... returns contact data |

Base: `https://open-ai-api.flashlabs.ai`, header `X-API-Key`.

Verified reads:

- `POST /meeting-svc/meeting/api/v1/booked/meeting/list` with `{page, pageSize}` returns all booked meetings: id, botJoin, botStatus, botName, eventTitle, attendeeList, bookedMeetingStartTime.
- `GET /meeting-svc/meeting/api/v1/booked/meeting/{id}` returns detail including `mediaUrl` (MP4 recording), meetingDuration, botStatus, shareId.
- `GET /meeting-svc/meeting/api/v1/booked/summary/{id}` returns `{finishStatus, summaryContent}`.

`summaryContent` schema:

- `meetingPurpose` (string)
- `keyTakeaways[]`
- `keyStakeholders[]` `{role, speaker}`
- `nextSteps[]`
- `topics[]` `{topicName, subTopics[]}`
- `clientReaction` `{clientBehavior[], clientNeeds[], clientPainPoints[], clientPositiveFeedback[]}`

What you get per bot meeting: the AI summary plus the video recording. There is no verbatim transcript endpoint on this surface (twelve shapes probed, all 404), and no sidecar files next to the video. If you need the raw words, transcribe the MP4 yourself (Part 2).

## Part 2. Transcription

Requirements: ffmpeg, Python 3.12, faster-whisper.

1. Convert: `ffmpeg -y -i meeting.mp4 -ar 16000 -ac 1 -c:a pcm_s16le meeting.wav`
2. Transcribe: `WhisperModel("small", device="cpu", compute_type="int8")` with `vad_filter=True`.

Known failures on a clean box and their fixes:

- ensurepip missing → venv creation fails. Use `pip install --user --break-system-packages` (PEP 668), or install `python3.12-venv`.
- PyAV incompatibility: recent `av` versions removed the `metadata_errors` kwarg that faster-whisper's audio loader passes. Do not fight the dependency. Convert to WAV and patch `faster_whisper.transcribe.decode_audio` with a stdlib `wave` reader. Patch the attribute in the **transcribe** module, not the audio module: transcribe.py binds the function at import time.
- Timing: ~39 minutes of audio, small int8 model, 4 CPU cores: model download plus roughly 15-20 minutes of transcription.

Working script: `examples/transcribe.py`.

## Part 3. Coaching generation

Input: the structured summary (Part 1) plus the transcript (Part 2).

The summary alone supports a full behavioral review. The transcript adds verbatim grounding and sometimes changes conclusions. Real example from this run: the summary said the prospect had "seen WeFlow"; the transcript revealed he had already cleared WeFlow through their TPRM process, which turned compliance from a formality into the competitive battle.

Output format people actually act on:

- Bottom line (one sentence)
- Do this on next call (numbered, specific, tied to real quotes)
- Stop doing (what went wrong and the fix)
- Keep doing (reinforce what worked)
- Checklist before the next call

Example: `examples/coaching-report.md`.

## Part 4. CRM push (HubSpot)

Auth: private app token (Bearer). Required scopes for this flow: `crm.objects.deals.write`, `crm.objects.notes.write`. A read-only token fails with `MISSING_SCOPES` (403) on the first write while reads keep working, which masks the problem.

Next step field: PATCH the deal and set `hs_next_step`. Convention used: `MM/DD "initials"` then the agreed steps.

Coaching note: `POST /crm/v3/objects/notes` with `hs_note_body` (HTML), then associate. The association endpoint that works: `POST /crm/v3/associations/note/deal/batch/create` with:

```json
{"inputs": [{"from": {"id": "<note_id>"}, "to": {"id": "<deal_id>"}, "type": "note_to_deal"}]}
```

Gotcha: the object ids go in the body, not in the URL path. The older `fromObjectId/toObjectId/types` shape is rejected with a 400 that names the required fields (`from, to, type`).

Verification pattern: after every write, read it back (GET the deal properties, GET the note, GET the note's associations) and confirm before declaring success. Every write in this run was verified this way.

## Part 5. MEDDPICC map

The same call data renders as a MEDDPICC map with verified vs OPEN markers: verified items are things the prospect actually said (quoted), OPEN items are gaps that double as discovery questions. Example: `examples/meddpicc-map.md`.

Status line that closes the loop: "6 of 8 sections verified from one call. Open gaps: Economic Buyer and Champion."

## Transferable lessons

1. Capability boundaries are per-host, not per-product. The same service can be session-gated on its direct host and API-key friendly on the gateway. Never conclude "needs a session" from one host.
2. Verify writes by read-back. A successful POST is not a successful task.
3. Payload shapes drift between API versions. Read the validation errors; they name the required fields.
4. No transcript endpoint does not mean no transcript. Summary + recording still close the loop; transcription is a local step.
5. Secrets stay in env files. Nothing in this repo contains keys or tokens.

## Files

- `examples/coaching-report.md`
- `examples/meddpicc-map.md`
- `examples/transcribe.py`
