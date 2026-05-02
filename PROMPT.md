# QR Code Generator Prototype

## System Requirements

Build a dynamic QR code system where:
- Users submit a long URL and get back a short URL token + QR code image
- The QR code encodes a short URL that redirects (302) to the original URL via your server
- Users can modify the target URL after QR code creation
- Users can delete a QR code (soft delete)
- Users can optionally set an expiration timestamp on create or update
- Deleted or expired links return appropriate HTTP status codes
- URL validation: format check, normalization, malicious URL blocking

## Design Questions

Answer these before you start coding:

1. **Static vs Dynamic QR Code:** Why does this system use dynamic QR codes (encode short URL) instead of static (encode original URL directly)? When would you choose static instead?
**Answer**: Dynamic QR codes encode a short URL pointing to our server, which then redirects to the final destination. This allows updating the destination URL without having to reprint or change the physical QR code. It also enables features like analytics (tracking scans) and access control (deletion/expiration). You would choose static QR codes when the data will never change, when you do not want to depend on a third-party server to maintain the link, or when encoding offline data like contact info (vCard) or Wi-Fi credentials.

2. **Token Generation:** How will you generate short URL tokens? What happens when two different URLs produce the same token? How does collision probability change as the number of tokens grows?
**Answer**: Tokens will be generated using a cryptographically secure random string generator (e.g., `secrets.token_urlsafe` in Python), generating random alphanumeric strings of length 8. By generating randomly, we allow the same long URL to have multiple distinct short links. If a collision occurs (we generate a token that already exists in the database), we will simply generate a new one until we find a unique token. The collision probability grows quadratically as the number of tokens grows due to the Birthday Paradox, but with a sufficiently large keyspace (e.g., 62^8 for 8-char Base62), collisions remain extremely rare for a prototype.

3. **Redirect Strategy:** Why 302 (temporary) instead of 301 (permanent)? What are the trade-offs for analytics, URL modification, and latency?
**Answer**: 302 (Temporary Redirect) indicates to the browser that the redirection is temporary and should not be cached. This ensures that every time a user scans the QR code, the request hits our server. This is essential for accurate analytics (counting every scan), enforcing expirations, and allowing the target URL to be modified dynamically. A 301 (Permanent Redirect) would be cached by browsers, bypassing our server on subsequent visits, which would break analytics and prevent URL updates from working for users who have cached the old redirect. The trade-off is latency: a 302 introduces a small server hop latency on every visit, whereas a 301 is faster after the first visit because it's locally cached.

4. **URL Normalization:** What normalization rules do you need? Why is `http://Example.com/` and `https://example.com` potentially the same URL?
**Answer**: Normalization rules include lowercasing the scheme and host, removing default ports (80 for HTTP, 443 for HTTPS), stripping trailing slashes from the domain if there's no path, and possibly prepending `https://` if the scheme is missing. `http://Example.com/` and `https://example.com` are potentially the same URL because domain names are case-insensitive, the trailing slash for the root path is usually optional, and most modern sites automatically upgrade `http` to `https` serving the identical content.

5. **Error Semantics:** What should happen when someone scans a deleted link vs a non-existent link? Should the HTTP status codes be different?
**Answer**: Yes, the HTTP status codes should be different. A deleted or expired link should return `410 Gone`, which explicitly tells the client that the resource used to exist but has been intentionally removed and won't return. A non-existent link (one that was never created) should return `404 Not Found`, indicating the server has no record of it and it might be a typo.

## Verification

Your prototype should pass all of these:

```bash
# Create a QR code
curl -X POST http://localhost:8000/api/qr/create \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com"}'

# Redirect
curl -o /dev/null -w "%{http_code}" http://localhost:8000/r/{token}

# Get info
curl http://localhost:8000/api/qr/{token}

# Update target URL
curl -X PATCH http://localhost:8000/api/qr/{token} \
  -H "Content-Type: application/json" \
  -d '{"url": "https://new-url.com"}'

# Redirect now goes to new URL
curl -o /dev/null -w "%{redirect_url}" http://localhost:8000/r/{token}

# Delete
curl -X DELETE http://localhost:8000/api/qr/{token}

# Redirect after delete
curl -o /dev/null -w "%{http_code}" http://localhost:8000/r/{token}

# Non-existent token
curl -o /dev/null -w "%{http_code}" http://localhost:8000/r/INVALID

# QR code image
curl -o /dev/null -w "%{http_code} %{content_type}" http://localhost:8000/api/qr/{token}/image

# Analytics
curl http://localhost:8000/api/qr/{token}/analytics
```
