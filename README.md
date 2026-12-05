# Lab 1 — URL Shortener on ECS (AWS CDK)

A FastAPI URL shortener running on an **ECS cluster backed by EC2 (ARM / t4g)**, deployed with AWS CDK (Python). It also has an on-demand monitoring task that emails a CPU report for the cluster.

## Architecture
- **ALB** (HTTP :80) → **ECS EC2 service** (min 3 tasks, spread across AZs, CPU auto-scaling at 70%)
- **Auto Scaling Group** (3–6 × t4g.small) used as the ECS capacity provider
- **EFS** mounted at `/data`, so all tasks share one `mappings.json`
- **Monitoring task**: samples CloudWatch CPU per container instance for 60 s, then sends a report through **SES**
- IAM roles are scoped to least privilege (SES identity, this cluster, the monitoring task definition)

## API
| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/shorten` | Body `{"url": "..."}` → returns an 8-char hash |
| GET | `/{short_url}` | 302 redirect to the long URL |
| DELETE | `/{short_url}` | Delete a mapping |
| POST | `/monitor` | Launch the monitoring task |

## Project layout
```
app.py                  # CDK entry point
lab1/main_stack.py      # Infrastructure stack
assets/api_server/      # FastAPI app + Dockerfile
assets/monitoring/      # CPU monitor + Dockerfile
```

## Deploy
Prerequisites: AWS CLI configured, CDK CLI, Docker, Python 3.12, and the default VPC in the target region.
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cdk bootstrap
cdk deploy --parameters SysAdminAddress=you@example.com
```
Confirm the SES verification email, then call the `ALB_DNS` output:
```bash
curl -X POST http://<ALB_DNS>/shorten -H 'Content-Type: application/json' -d '{"url":"https://example.com"}'
```
Tear down with `cdk destroy`.
