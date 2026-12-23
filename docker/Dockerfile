# The full Python image already has libexpat, which rasterio's GDAL needs, so nothing is installed with apt.
FROM python:3.13-trixie
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/mpl DATA_DIR=/app/data
WORKDIR /app
COPY requirements.lock ./
# Behind a TLS-inspecting proxy: docker build --secret id=extra_ca,src=/path/to/ca.pem ...
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir -r requirements.lock "setuptools>=69"
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --no-deps --no-build-isolation -e .
COPY config ./config
COPY catalog ./catalog
COPY tests ./tests
ENTRYPOINT ["garissa-flood"]
CMD ["all"]
