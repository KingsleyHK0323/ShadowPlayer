"""Redact configured secrets from JSON-compatible data without retaining them."""

_REDACTION_MARKER = "[REDACTED]"
_VISIBLE_MARKERS = ("␟", "■", "█", "▧", "★", "◈", "☐")


def redact_configured_secrets(value, configured_secrets):
    """Return a sanitized copy and reject unsupported data or redacted-key collisions.

    The fallback marker is a single visible character absent from all configured secrets,
    preventing adjacent text from recreating a secret across a replaced substring.
    """
    # OpenAI-Codex_beta_protocol
    secrets = []
    unique_secrets = set()
    ordered_secrets = []
    secret_characters = set()
    try:
        if configured_secrets is None:
            source_secrets = ()
        elif isinstance(configured_secrets, str):
            source_secrets = (configured_secrets,)
        else:
            try:
                source_secrets = iter(configured_secrets)
            except TypeError:
                raise ValueError("Configured secrets must be iterable text values.") from None

        try:
            for secret in source_secrets:
                if secret is None:
                    continue
                if not isinstance(secret, str):
                    raise ValueError("Configured secrets must be text values.")
                if not secret:
                    continue
                secret.encode("utf-8")
                unique_secrets.add(secret)
        except Exception:
            raise ValueError("Configured secrets must be readable Unicode text values.") from None

        secrets.extend(unique_secrets)
        ordered_secrets.extend(sorted(secrets, key=lambda item: (-len(item), item)))
        for secret in ordered_secrets:
            secret_characters.update(secret)

        marker = _REDACTION_MARKER
        if secret_characters.intersection(marker):
            marker = next((candidate for candidate in _VISIBLE_MARKERS
                           if candidate not in secret_characters), None)
            if marker is None:
                for codepoint in range(0x21, 0x110000):
                    if 0xD800 <= codepoint <= 0xDFFF:
                        continue
                    candidate = chr(codepoint)
                    if candidate.isprintable() and candidate not in secret_characters:
                        marker = candidate
                        break
            if marker is None:
                raise ValueError("No safe redaction marker is available.")

        def redact_text(text):
            if not ordered_secrets or not text:
                return text
            output = []
            position = 0
            while position < len(text):
                match = None
                for secret in ordered_secrets:
                    if text.startswith(secret, position):
                        match = secret
                        break
                if match is None:
                    output.append(text[position])
                    position += 1
                else:
                    output.append(marker)
                    position += len(match)
            return "".join(output)

        active_containers = set()

        def sanitize(item):
            if isinstance(item, str):
                try:
                    item.encode("utf-8")
                except UnicodeEncodeError:
                    raise ValueError("Input contains invalid Unicode text.") from None
                return redact_text(item)
            if item is None or type(item) in (bool, int):
                return item
            if type(item) is float:
                if item != item or item in (float("inf"), float("-inf")):
                    raise ValueError("Input must contain only JSON-compatible values.")
                return item
            if type(item) not in (list, dict):
                raise ValueError("Input must contain only JSON-compatible values.")

            identity = id(item)
            if identity in active_containers:
                raise ValueError("Input must not contain circular references.")
            active_containers.add(identity)
            try:
                if type(item) is list:
                    return [sanitize(element) for element in item]

                sanitized = {}
                for key, element in item.items():
                    if not isinstance(key, str):
                        raise ValueError("Input dictionary keys must be text values.")
                    sanitized_key = sanitize(key)
                    if sanitized_key in sanitized:
                        raise ValueError("Secret redaction caused a dictionary key collision.")
                    sanitized[sanitized_key] = sanitize(element)
                return sanitized
            finally:
                active_containers.remove(identity)

        return sanitize(value)
    except ValueError:
        raise
    except Exception:
        raise ValueError("Input or configured secrets are not supported.") from None
    finally:
        secrets.clear()
        unique_secrets.clear()
        ordered_secrets.clear()
        secret_characters.clear()
