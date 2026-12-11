FROM busybox@sha256:a7dbc319b1438115a207e11930dc4bb3e643dcb3ec0bdd694bb36cd8fad289ec
COPY --chown=1000:1000 plugins/ /opt/nt548-plugins/
COPY --chmod=0444 plugins.sha256 /opt/nt548-plugins.sha256
COPY --chmod=0555 prepare-plugins.sh /usr/local/bin/nt548-prepare-plugins
