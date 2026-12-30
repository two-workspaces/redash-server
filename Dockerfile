FROM redash/redash:26.9.0
COPY --chmod=755 railway/ /opt/railway/
ENTRYPOINT ["/opt/railway/entrypoint.sh"]
