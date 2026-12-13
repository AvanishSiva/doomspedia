FROM public.ecr.aws/lambda/python:3.12

COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0 /lambda-adapter /opt/extensions/lambda-adapter

ENV FASTEMBED_CACHE_PATH=/opt/models \
    PORT=8080 \
    AWS_LWA_INVOKE_MODE=response_stream \
    LLM_PROVIDER=anthropic \
    PYTHONUNBUFFERED=1

WORKDIR /var/task

COPY rag/requirements.txt rag/requirements.txt
RUN pip install --no-cache-dir -r rag/requirements.txt

COPY rag/search.py rag/load.py rag/load_v2.py rag/
RUN cd rag && python -c "from search import dense_model, bm25_model, rerank_model; dense_model(); bm25_model(); rerank_model()"
RUN chmod -R a+rX /opt/models

ENV HF_HUB_OFFLINE=1

COPY rag/ rag/
COPY data/corpus/ data/corpus/
COPY data/eval/results/cache_threshold.txt data/eval/results/

WORKDIR /var/task/rag
ENTRYPOINT ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]