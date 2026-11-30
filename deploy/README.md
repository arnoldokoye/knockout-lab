# AWS Lambda Container Deployment

Packages the quantized `Qwen/Qwen3-1.7B` LoRA knockout extractor (GGUF) into an `arm64` AWS Lambda container image using `llama-cpp-python`. The handler supports both direct Lambda invocations (`{"title", "text"}`) and Lambda Function URLs (`GET` health check, `OPTIONS` CORS preflight, `POST` extraction).

## Build

Place your quantized GGUF model at `model/model.gguf` in the repository root.

The Docker build context is the **repository root** with `-f deploy/Dockerfile` (so `knockout/`, `scripts/prelabel.py`, `deploy/*.py`, and `model/model.gguf` are accessible). `deploy/Dockerfile.dockerignore` excludes paths (`data/`, `out/`, `.venv/`, `tests/`, `.git/`, etc.); BuildKit applies it automatically because it sits next to the Dockerfile and shares its name.

```sh
docker build --platform linux/arm64 -f deploy/Dockerfile -t knockout-lambda .
```

`llama-cpp-python` is compiled from source with `CMAKE_ARGS="-DGGML_NATIVE=OFF"` so an image built on Apple Silicon (M2) runs cleanly on AWS Lambda Graviton (`arm64`).

## Local test (Lambda Runtime Interface Emulator)

The `public.ecr.aws/lambda/python:3.12-arm64` base image includes the Lambda Runtime Interface Emulator (RIE):

```sh
docker run --rm -p 9000:8080 knockout-lambda
```

In another terminal, invoke the handler with the synthetic sample event:

```sh
curl -sS -X POST "http://localhost:9000/2015-03-31/functions/function/invocations" \
  -H "Content-Type: application/json" \
  -d @deploy/events/sample.json | python3 -m json.tool
```

Optional environment variables you can pass via `-e`:
- `MODEL_PATH` (default `/opt/model/model.gguf`)
- `N_THREADS` (default: CPU count; set `-e N_THREADS=4` on an M1/M2 host so threads stay on performance cores)
- `MODEL_NAME` (default `knockout-q17-q4_k_m`)
- `MAX_CHARS` (default `30000`)
- `DEMO_KEY` (if set, Function URL `POST` requests must send matching `x-demo-key` header)
- `RETURN_RAW=1` (include raw model completion string in response; off by default)

## Deploy to AWS (`us-east-2`)

Set placeholders once (no real account IDs are hardcoded):

```sh
export AWS_REGION=us-east-2
export ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export ECR_URI="${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/knockout-lambda"
export FUNCTION_NAME=knockout-lambda
export ROLE_NAME=knockout-lambda-role
```

### 1. Create ECR repository and push the image

```sh
aws ecr create-repository \
  --repository-name knockout-lambda \
  --region "${AWS_REGION}"

aws ecr get-login-password --region "${AWS_REGION}" \
  | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

docker tag knockout-lambda:latest "${ECR_URI}:latest"
docker push "${ECR_URI}:latest"
```

### 2. Create the IAM execution role

```sh
aws iam create-role \
  --role-name "${ROLE_NAME}" \
  --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Principal": {"Service": "lambda.amazonaws.com"},
      "Action": "sts:AssumeRole"
    }]
  }'

aws iam attach-role-policy \
  --role-name "${ROLE_NAME}" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

Wait a few seconds for IAM propagation before creating the function.

### 3. Create the Lambda function

Uses `arm64`, 3,008 MB memory, a 300 s timeout, and default ephemeral storage (512 MB). New accounts cannot exceed 3,008 MB; use 10,240 MB (6 vCPUs) once the account limit allows it.

```sh
aws lambda create-function \
  --function-name "${FUNCTION_NAME}" \
  --package-type Image \
  --code ImageUri="${ECR_URI}:latest" \
  --role "arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}" \
  --architectures arm64 \
  --memory-size 3008 \
  --timeout 300 \
  --environment "Variables={MODEL_NAME=knockout-q17-q4_k_m,DEMO_KEY=replace-with-a-random-secret}" \
  --region "${AWS_REGION}"
```

### 4. Cap cost with reserved concurrency

Limit concurrent executions to 2:

```sh
aws lambda put-function-concurrency \
  --function-name "${FUNCTION_NAME}" \
  --reserved-concurrent-executions 2 \
  --region "${AWS_REGION}"
```

### 5. Create a Function URL (with CORS and `DEMO_KEY`)

```sh
aws lambda create-function-url-config \
  --function-name "${FUNCTION_NAME}" \
  --auth-type NONE \
  --cors '{"AllowOrigins":["*"],"AllowMethods":["GET","POST","OPTIONS"],"AllowHeaders":["content-type","x-demo-key"]}' \
  --region "${AWS_REGION}"

aws lambda add-permission \
  --function-name "${FUNCTION_NAME}" \
  --statement-id FunctionURLAllowPublicAccess \
  --action lambda:InvokeFunctionUrl \
  --principal "*" \
  --function-url-auth-type NONE \
  --region "${AWS_REGION}"

aws lambda add-permission \
  --function-name "${FUNCTION_NAME}" \
  --statement-id FunctionURLInvokeAllowPublicAccess \
  --action lambda:InvokeFunction \
  --principal "*" \
  --invoked-via-function-url \
  --region "${AWS_REGION}"
```

Current Lambda requires both permissions for a public Function URL. Use `${ECR_URI}:q17-q4` (or your own tag) in place of `:latest` if you tag images by model.

Because `--auth-type NONE` exposes a public HTTPS endpoint, set `DEMO_KEY` in the function's environment variables and include `-H "x-demo-key: <your-secret>"` on `POST` requests. `GET` returns a small health payload (`{"status": "ok", "model": "..."}`) and `OPTIONS` returns `204` for CORS preflight.

### 6. Update after rebuilding the image

```sh
docker build --platform linux/arm64 -f deploy/Dockerfile -t knockout-lambda .
docker tag knockout-lambda:latest "${ECR_URI}:latest"
docker push "${ECR_URI}:latest"

aws lambda update-function-code \
  --function-name "${FUNCTION_NAME}" \
  --image-uri "${ECR_URI}:latest" \
  --region "${AWS_REGION}"
```

### 7. Delete everything

```sh
aws lambda delete-function-url-config \
  --function-name "${FUNCTION_NAME}" \
  --region "${AWS_REGION}"

aws lambda delete-function \
  --function-name "${FUNCTION_NAME}" \
  --region "${AWS_REGION}"

aws iam detach-role-policy \
  --role-name "${ROLE_NAME}" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole

aws iam delete-role \
  --role-name "${ROLE_NAME}"

aws ecr delete-repository \
  --repository-name knockout-lambda \
  --force \
  --region "${AWS_REGION}"
```

## Cost and latency notes

- **Latency (measured 2026-11-28, 3,008 MB):** 91 s cold start, about 23 s per warm request on the sample posting; peak memory 2,741 MB.
- **Lambda free tier:** 400,000 GB-seconds/month. At 10 GB memory and ~15 s per request (150 GB-seconds/request), roughly 2,600 requests/month fit within the free tier.
- **ECR storage:** about $0.10 USD/GB-month for the container image.
- **Cost cap:** reserved concurrency of 2 prevents runaway parallel invocations.

## Deploy with AWS SAM

`deploy/template.yaml` defines the same `arm64` Lambda container function, 3,008 MB memory, 300 s timeout, reserved concurrency of 2, basic execution role, and public Function URL as the manual CLI steps above. This template reproduces the manually deployed stack and has not itself been deployed yet.

Prerequisites: AWS SAM CLI, Docker running locally, and the quantized model placed at `model/model.gguf` in the repository root.

Run these commands from the repository root:

```sh
# Build the arm64 container image from deploy/Dockerfile with repo root as context
sam build -t deploy/template.yaml

# Invoke the built container locally with the synthetic sample event
sam local invoke -e deploy/events/sample.json

# Deploy interactively (select us-east-2, set DemoKey, and configure the ECR repository)
sam deploy --guided
```
