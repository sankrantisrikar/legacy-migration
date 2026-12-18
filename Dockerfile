# Not built here: no Docker daemon was available. Unverified.
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Fail the image build if the new code no longer matches the golden master.
RUN python -m lma replay
EXPOSE 8000
CMD ["uvicorn", "lma.api:app", "--host", "0.0.0.0", "--port", "8000"]
