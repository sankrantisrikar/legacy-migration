FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY legacy legacy
COPY lma lma
COPY specs specs
COPY data data
COPY results results
RUN useradd app && mkdir state && chown app state
USER app
# Fail the image build if the new code no longer matches the recording.
RUN python -m lma replay
EXPOSE 8000
CMD ["uvicorn", "lma.api:app", "--host", "0.0.0.0", "--port", "8000"]
