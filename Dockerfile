FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY troko_mcp.py .

CMD ["python", "-u", "troko_mcp.py"]
