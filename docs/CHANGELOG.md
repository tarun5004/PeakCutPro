# PeakCutPro V2 changelog

## Local development branch

- Added content strategies and optional multilingual speech. English and Arabic legacy recognition remain available.
- Added bounded candidate judgment, component scores, optional selected-frame evidence and three reviewable
  title choices. A candidate request with an unknown outcome pauses automatic replay instead of sending again.
- Studio can queue clip generation for a supported link or an owned upload after permission confirmation.
  The queue accepts clip settings only and excludes campaign publishing options. Open an automatically
  selected clip against its original video when the original remains available.
- Added local readiness, a private non-root Compose profile, SQLite backup verification and a regression workflow.
- Synthetic upload-to-export evaluation uses real FFmpeg and controlled speech and model responses.
  Real Hindi/Hinglish quality, independent workers, shared storage and cloud acceptance remain open.
