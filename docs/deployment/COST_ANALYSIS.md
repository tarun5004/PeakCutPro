# PeakCutPro V2 cost scenarios

Prices checked on 2026-12-22 UTC. All amounts are USD estimates before tax. The model and infrastructure
references supply prices for comparison. Provider availability, transcription quality and end-to-end runtime
still need to be measured before selecting cloud hardware or a paid model.

## Workload and rates

- One 30-minute source, three 30-second exports, 12 minutes of total CPU worker wall time assumed on two
  vCPUs with 4 GiB RAM. The 12 minutes include startup, downloading, local ASR, analysis and rendering.
  Short speech observations are recorded separately in the [evaluation report](../testing/EVALUATION_REPORT.md).
- One candidate-analysis batch plus three metadata calls, totaling 8,000 input and 2,000 output tokens
  assumed across the four calls. Gemini 3.1 Flash-Lite text, image and video input is listed at $0.25 per
  million input tokens and $1.50 per million output tokens. This gives an assumed $0.005/video.
  [Google pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite)
- DigitalOcean Basic shared CPU 2 vCPUs, 4 GiB RAM, 80 GiB SSD and 4,000 GiB transfer at $24/month.
  [DigitalOcean Droplet pricing](https://www.digitalocean.com/pricing/droplets)
- AWS Fargate Linux x86, US East (N. Virginia), $0.000011244/vCPU-second and $0.000001235/GiB-second.
  Two vCPUs and 4 GiB for 720 seconds cost about $0.01975/video. The model assumes no extra ephemeral
  storage beyond the included 20 GiB. [AWS Fargate pricing](https://aws.amazon.com/fargate/pricing/)
- AWS S3 Standard modeling rate $0.023/GB-month and $0.005/1,000 writes. Assume $0.0004/1,000 reads,
  four writes, six reads, and 0.25 GB-month of retained input and output per video. This gives
  approximately $0.00577/video. Confirm the read and storage table for the selected region before ordering.
  [S3 pricing](https://aws.amazon.com/s3/pricing/)
- Managed ASR comparison uses the Deepgram Nova-3 multilingual pay-as-you-go **streaming** rate, about
  $0.35/audio hour or $0.175 per 30-minute video. A file-based quote may be lower. This is a comparison only.
  [Deepgram pricing](https://deepgram.com/pricing)
- At 0.1 GB export/download traffic per video, 1,000 jobs contribute 100 GB/month. The modeled AWS
  egress is $0 only when the account has the 100 GB internet transfer allowance available and uses the
  same region for compute and objects. As a sensitivity assumption, charging $0.09/GB on every GB adds
  $0.009/video. NAT, cross-region traffic, repeat downloads and retries add charges.
  [AWS data transfer allowance](https://aws.amazon.com/ec2/pricing/on-demand/)

## Estimated monthly bills

| Profile | 10 videos | 100 videos | 1,000 videos |
|---|---:|---:|---:|
| Local-only CPU and local model | $0.03 | $0.32 | $3.20 |
| Single VPS with local ASR and hosted clip analysis | $24.05 | $24.50 | $29.00 + storage |
| On-demand Fargate, persistent $24 API/controller, S3 and hosted analysis | $24.31 | $27.05 | $54.52 |
| Managed ASR and hosted analysis, $24 controller, six-minute Fargate render and S3 | $25.96 | $43.56 | $219.65 |
| Hybrid local CPU + hosted analysis and controller, S3 | $24.14 | $25.40 | $37.97 |

The local-only line assumes an existing computer, 80 W incremental load for 12 minutes and $0.20/kWh,
equal to $0.0032/video. Hardware, idle electricity, storage purchases and all-local AI quality remain
separate. The VPS line includes idle compute. At 1,000 videos the assumed 250 GB retained exceeds its
80 GiB disk. For illustration, moving all retained media to S3 adds about $5.77/month before transfer.
The controller estimate covers a single host and its disk. A managed database, queue, registry, logs,
backups, fixed networking and high availability must be priced separately when chosen.

At the assumed runtime, 1,000 videos occupy about 200 worker-hours per month. Throughput will depend
on shared CPU, concurrent uploads, long videos and queue latency. For this PC, use local execution to
measure real clipping quality and render time. The single-server profile is the first conditional cloud
candidate for continuous access. The on-demand profile needs the durable worker and storage integration
before a production comparison. No cloud workload or managed-model quality benchmark was run for these figures.
