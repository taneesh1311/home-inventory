// Cloudflare Worker on example.com: the permanent public link printed on stickers.
// HTTPS://EXAMPLE.COM/I/21000001 forwards to the private inventory app on the home network.
// It holds no data and reveals only the private address, which is unreachable from outside.
// Later the native iPhone app will claim /i/* (Universal Links) by serving
// /.well-known/apple-app-site-association from here, with no reprint of stickers.
const APP = "https://inventory.example.com:8444";

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const match = url.pathname.match(/^\/i\/([0-9]{8})\/?$/i);
    if (match) {
      return new Response(null, {
        status: 302,
        headers: { Location: `${APP}/items/${match[1]}/`, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" },
      });
    }
    return new Response("Not found", { status: 404, headers: { "Cache-Control": "no-store" } });
  },
};
