FROM public.ecr.aws/lambda/python:3.12-arm64

COPY deploy/requirements.txt /tmp/requirements.txt

# Compile llama-cpp-python from source with GGML_NATIVE=OFF so an Apple Silicon
# build host produces portable arm64 code that runs on AWS Lambda Graviton.
# Build tools stay installed: removing them can also remove libgomp, which llama.cpp loads at runtime.
RUN dnf install -y gcc-c++ cmake make \
    && CMAKE_ARGS="-DGGML_NATIVE=OFF" pip install --no-cache-dir --no-binary llama-cpp-python -r /tmp/requirements.txt \
    && dnf clean all \
    && rm -rf /var/cache/dnf /tmp/requirements.txt

COPY knockout/ ${LAMBDA_TASK_ROOT}/knockout/
COPY scripts/prelabel.py ${LAMBDA_TASK_ROOT}/scripts/prelabel.py
COPY deploy/*.py ${LAMBDA_TASK_ROOT}/
COPY model/model.gguf /opt/model/model.gguf

ENV MODEL_PATH=/opt/model/model.gguf

CMD ["handler.handler"]
