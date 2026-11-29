FROM caddy:2-builder AS builder
ARG DNS_MODULE
RUN test -n "${DNS_MODULE}" && xcaddy build "v${CADDY_VERSION#v}" --with "${DNS_MODULE}"

FROM caddy:2
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
