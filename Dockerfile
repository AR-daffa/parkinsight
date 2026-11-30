FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860

WORKDIR /app

# Non-root user sesuai standar Hugging Face Spaces (UID 1000)
RUN useradd -m -u 1000 user

COPY --chown=user:user backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/backend/requirements.txt

COPY --chown=user:user backend /app/backend
RUN mkdir -p /app/backend/data && \
    rm -f /app/backend/data/*.db && \
    chown -R user:user /app/backend/data

# Salin hanya artefak ML yang dibutuhkan oleh ParkingEngine & ParkingMLService
COPY --chown=user:user ml/kdd/artifacts/02_preprocessing/output/02_occupancy_5min.csv \
    /app/ml/kdd/artifacts/02_preprocessing/output/02_occupancy_5min.csv
COPY --chown=user:user ml/kdd/artifacts/05_evaluation/output/model_metadata.json \
    /app/ml/kdd/artifacts/05_evaluation/output/model_metadata.json
COPY --chown=user:user \
    ml/kdd/artifacts/04_data_mining/output/04_models/rf_car_t10.joblib \
    ml/kdd/artifacts/04_data_mining/output/04_models/rf_car_t15.joblib \
    ml/kdd/artifacts/04_data_mining/output/04_models/rf_car_t30.joblib \
    ml/kdd/artifacts/04_data_mining/output/04_models/rf_motor_t10.joblib \
    ml/kdd/artifacts/04_data_mining/output/04_models/rf_motor_t15.joblib \
    ml/kdd/artifacts/04_data_mining/output/04_models/rf_motor_t30.joblib \
    /app/ml/kdd/artifacts/04_data_mining/output/04_models/

USER user

EXPOSE 7860

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
