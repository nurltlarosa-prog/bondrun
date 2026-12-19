FROM python:3.12-slim
WORKDIR /app
COPY bondrun.py rates.py schema.sql report.sql ./
COPY data/ data/
USER 10001:10001
EXPOSE 8000
CMD ["python", "bondrun.py", "--host", "0.0.0.0"]
