FROM python:3.12-slim
WORKDIR /app
COPY doc_intel ./doc_intel
COPY pyproject.toml README.md ./
# Local/demo use only: the API has no authentication. Do not publish this
# port on an untrusted network.
ENV DOCINTEL_HOST=0.0.0.0 DOCINTEL_PORT=8768 DOCINTEL_DATA=/data/documents.json
RUN mkdir -p /data && useradd --system --no-create-home appuser \
    && chown -R appuser /app /data
USER appuser
VOLUME ["/data"]
EXPOSE 8768
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8768/health', timeout=2)"
CMD ["python","-m","doc_intel","serve","--seed-demo"]
