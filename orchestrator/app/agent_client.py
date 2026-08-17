"""AgentClient — the boundary between the orchestrator and the LLM.

Design note (see Section 3.3 / Tech Stack Rationale of the architecture doc):
every stage handler calls AgentClient.run_stage(...) instead of talking to
Claude directly. This keeps stage handlers agnostic to whether a real API
key is configured.

- If ANTHROPIC_API_KEY is set: calls the real Claude API and asks for a
  structured JSON response matching the stage's expected shape.
- If not set: returns a deterministic, clearly-labeled SIMULATED response.
  Every simulated response includes "agent_mode": "simulated" so it is never
  mistaken for a real model output when the audit log or console is reviewed.

This lets the full orchestration mechanism (gates, retries, rollback, audit,
metrics) run and be demoed end-to-end without requiring an API key, while
still being upgradeable to real agent execution by setting one env var.
"""
import json
from app.config import ANTHROPIC_API_KEY, AGENT_MODE

_client = None
if AGENT_MODE == "real":
    try:
        import anthropic
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    except Exception:
        _client = None


class AgentExecutionError(Exception):
    pass


# Deterministic simulated payloads, keyed by [stage_name][scenario_type].
# These stand in for a real LLM response when no API key is configured.
# Each scenario_type gets genuinely different content — not just the
# greenfield template re-run — so the greenfield/brownfield/ambiguous
# evidence in the docs is real, distinguishable output.
_SIMULATED_RESPONSES = {
    "requirements": {
        "greenfield": lambda requirement_text: {
            "normalized_requirement": (
                f"Interpreted request: '{requirement_text}'. Normalized into: implement/modify the URL "
                "shortener's create+redirect flow with input validation, per documented assumptions."
            ),
            "assumptions": [
                "Short codes are 7-character Base62, collision-checked against a unique DB constraint.",
                "No authentication is required for this prototype.",
                "Only click count and timestamp are tracked as analytics.",
            ],
            "ambiguities_resolved": [
                "The request did not specify validation rules for submitted URLs — assumed malformed/blank URLs must be rejected with 400."
            ],
        },
        "brownfield": lambda requirement_text: {
            "normalized_requirement": (
                f"Interpreted change request: '{requirement_text}'. Normalized into: add link-expiration "
                "enforcement to the existing create+redirect flow, reusing the already-present expires_at column."
            ),
            "assumptions": [
                "Expired links should return 404, not a redirect, to avoid leaking stale destinations.",
                "Expiration is opt-in per link (a null expires_at means the link never expires), preserving existing behavior for links created before this change.",
            ],
            "ambiguities_resolved": [
                "The request did not specify the default expiry window — assumed no default; expiration is only enforced when the caller explicitly sets one."
            ],
        },
        "ambiguous": lambda requirement_text: {
            "normalized_requirement": (
                f"Interpreted vague request: '{requirement_text}'. Considered three candidate interpretations: "
                "(1) shorter/more memorable codes, (2) social-preview metadata, (3) a QR-code representation of "
                "the short link. Selected (3) — a QR code — as the most concrete, buildable interpretation of "
                "'easier to share' within the current scope, and normalized the request accordingly."
            ),
            "assumptions": [
                "The request is interpreted as 'add a shareable QR code representation', not a change to the short-code format itself.",
                "No new persistence is required — the QR code is derived on demand from the existing short URL.",
            ],
            "ambiguities_resolved": [
                "The original request did not specify what 'easier to share' means — this is the clarification step, not a guess executed silently; it is logged here for human review before Design proceeds."
            ],
        },
    },
    "design": {
        "greenfield": lambda requirement_text: {
            "api_design": "POST /api/shorten validates the incoming URL and returns 400 Bad Request for blank/malformed input, matching RFC 3986 basic structure checks.",
            "schema_change": False,
            "notes": "No persistence schema change required — validation is enforced in the service layer, not the data model.",
        },
        "brownfield": lambda requirement_text: {
            "api_design": "GET /{code} checks url_mapping.expires_at (already present in the schema) before redirecting; expired-but-still-active rows return 404 instead of 302.",
            "schema_change": False,
            "notes": "Codebase reasoning: impacted files identified as UrlMapping.java (expires_at field already exists, unused today), ShortCodeService.resolve() (the redirect lookup path), and the url_mapping table itself (no migration needed — column already present). No new schema change required.",
        },
        "ambiguous": lambda requirement_text: {
            "api_design": "New GET /api/qr/{code} endpoint returns a QR-code image URL for the corresponding short link, without modifying the existing /api/shorten or /{code} contracts.",
            "schema_change": False,
            "notes": "Purely additive endpoint — no impact on existing create/redirect flows, chosen deliberately to keep the ambiguous-scenario change low-risk given the interpretation was inferred, not explicitly requested.",
        },
    },
    "implementation": {
        "greenfield": lambda requirement_text: {
            "file_path": "src/main/java/com/example/urlshortener/validation/UrlValidator.java",
            "summary": "Add UrlValidator utility enforcing non-blank, well-formed URL input for the shorten endpoint.",
            "code_snippet": _JAVA_VALIDATOR_SNIPPET,
        },
        "brownfield": lambda requirement_text: {
            "file_path": "src/main/java/com/example/urlshortener/service/ExpirationPolicy.java",
            "summary": "Add ExpirationPolicy utility used by ShortCodeService.resolve() to treat links past their expires_at as not found.",
            "code_snippet": _JAVA_EXPIRATION_SNIPPET,
        },
        "ambiguous": lambda requirement_text: {
            "file_path": "src/main/java/com/example/urlshortener/service/QrCodeUrlBuilder.java",
            "summary": "Add QrCodeUrlBuilder utility that derives a QR-code image URL from an existing short URL, addressing the clarified 'easier to share' interpretation.",
            "code_snippet": _JAVA_QR_SNIPPET,
        },
    },
    "testing": {
        "greenfield": lambda requirement_text: {
            "test_file_path": "src/test/java/com/example/urlshortener/validation/UrlValidatorTest.java",
            "summary": "Unit tests covering blank input, malformed input, and a valid URL for UrlValidator.",
            "test_code": _JAVA_VALIDATOR_TEST_SNIPPET,
        },
        "brownfield": lambda requirement_text: {
            "test_file_path": "src/test/java/com/example/urlshortener/service/ExpirationPolicyTest.java",
            "summary": "Unit tests covering a non-expiring link, a not-yet-expired link, and an expired link.",
            "test_code": _JAVA_EXPIRATION_TEST_SNIPPET,
        },
        "ambiguous": lambda requirement_text: {
            "test_file_path": "src/test/java/com/example/urlshortener/service/QrCodeUrlBuilderTest.java",
            "summary": "Unit tests covering QR URL construction for a short code.",
            "test_code": _JAVA_QR_TEST_SNIPPET,
        },
    },
    "documentation": {
        "greenfield": lambda requirement_text: {
            "summary": "Document the new validation behavior in API_DOCS.md.",
            "doc_section": (
                "\n### POST /api/shorten — Input Validation\n"
                "Requests with a blank or malformed `longUrl` field now return `400 Bad Request` "
                "with a JSON error body, instead of failing later at redirect time.\n"
            ),
        },
        "brownfield": lambda requirement_text: {
            "summary": "Document link-expiration behavior in API_DOCS.md.",
            "doc_section": (
                "\n### GET /{code} — Link Expiration\n"
                "Links with an `expiresAt` in the past now return `404 Not Found` on redirect, "
                "instead of redirecting to a stale destination. Links with no `expiresAt` set are unaffected.\n"
            ),
        },
        "ambiguous": lambda requirement_text: {
            "summary": "Document the new QR-code endpoint in API_DOCS.md, including a note on how the request was interpreted.",
            "doc_section": (
                "\n### GET /api/qr/{code} — Shareable QR Code (added in response to an ambiguous request)\n"
                "Returns a QR-code image URL for the given short code. Added as the concrete interpretation "
                "of a request to make links 'easier to share' — see the run's decision log for the full "
                "clarification reasoning and the alternative interpretations that were considered and set aside.\n"
            ),
        },
    },
    "release_readiness": {
        "greenfield": lambda requirement_text: {
            "release_summary": "All stages passed their gates; validation change is scoped, tested, and documented. Ready for human release approval.",
        },
        "brownfield": lambda requirement_text: {
            "release_summary": "Expiration enforcement reuses an existing column, is additive to the redirect path, and is fully tested. Ready for human release approval.",
        },
        "ambiguous": lambda requirement_text: {
            "release_summary": "The QR-code interpretation is implemented as a purely additive endpoint with no impact on existing contracts. Flag for human confirmation that this interpretation matches actual intent before release.",
        },
    },
}

_JAVA_VALIDATOR_SNIPPET = """package com.example.urlshortener.validation;

import java.net.URI;
import java.net.URISyntaxException;

/**
 * Generated by the orchestrator's Implementation stage.
 * Enforces that a submitted long URL is non-blank and well-formed
 * before a short code is ever created for it.
 */
public final class UrlValidator {

    private UrlValidator() {
    }

    public static boolean isValid(String candidateUrl) {
        if (candidateUrl == null || candidateUrl.isBlank()) {
            return false;
        }
        try {
            URI uri = new URI(candidateUrl.trim());
            String scheme = uri.getScheme();
            return uri.isAbsolute()
                    && (\"http\".equalsIgnoreCase(scheme) || \"https\".equalsIgnoreCase(scheme))
                    && uri.getHost() != null
                    && !uri.getHost().isBlank();
        } catch (URISyntaxException e) {
            return false;
        }
    }
}
"""

_JAVA_VALIDATOR_TEST_SNIPPET = """package com.example.urlshortener.validation;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Generated by the orchestrator's Testing stage.
 */
class UrlValidatorTest {

    @Test
    void rejectsBlankUrl() {
        assertFalse(UrlValidator.isValid(\"\"));
        assertFalse(UrlValidator.isValid(\"   \"));
        assertFalse(UrlValidator.isValid(null));
    }

    @Test
    void rejectsMalformedUrl() {
        assertFalse(UrlValidator.isValid(\"not a url\"));
        assertFalse(UrlValidator.isValid(\"ftp://example.com/file\"));
    }

    @Test
    void acceptsWellFormedHttpUrl() {
        assertTrue(UrlValidator.isValid(\"https://www.example.com/path?query=1\"));
        assertTrue(UrlValidator.isValid(\"http://example.com\"));
    }
}
"""

_JAVA_EXPIRATION_SNIPPET = """package com.example.urlshortener.service;

import com.example.urlshortener.entity.UrlMapping;
import java.time.OffsetDateTime;

/**
 * Generated by the orchestrator's Implementation stage (brownfield scenario).
 * Codebase reasoning: UrlMapping.expiresAt already exists in the schema and
 * entity but was never enforced at redirect time — this closes that gap
 * without any migration.
 */
public final class ExpirationPolicy {

    private ExpirationPolicy() {
    }

    public static boolean isExpired(UrlMapping mapping) {
        OffsetDateTime expiresAt = mapping.getExpiresAt();
        return expiresAt != null && expiresAt.isBefore(OffsetDateTime.now());
    }
}
"""

_JAVA_EXPIRATION_TEST_SNIPPET = """package com.example.urlshortener.service;

import com.example.urlshortener.entity.UrlMapping;
import org.junit.jupiter.api.Test;
import java.time.OffsetDateTime;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Generated by the orchestrator's Testing stage (brownfield scenario).
 */
class ExpirationPolicyTest {

    @Test
    void nonExpiringLinkIsNeverExpired() {
        UrlMapping mapping = new UrlMapping();
        mapping.setExpiresAt(null);
        assertFalse(ExpirationPolicy.isExpired(mapping));
    }

    @Test
    void futureExpiryIsNotYetExpired() {
        UrlMapping mapping = new UrlMapping();
        mapping.setExpiresAt(OffsetDateTime.now().plusDays(1));
        assertFalse(ExpirationPolicy.isExpired(mapping));
    }

    @Test
    void pastExpiryIsExpired() {
        UrlMapping mapping = new UrlMapping();
        mapping.setExpiresAt(OffsetDateTime.now().minusDays(1));
        assertTrue(ExpirationPolicy.isExpired(mapping));
    }
}
"""

_JAVA_QR_SNIPPET = """package com.example.urlshortener.service;

/**
 * Generated by the orchestrator's Implementation stage (ambiguous scenario).
 * Concrete interpretation of a vague 'make links easier to share' request —
 * see this run's decision_log for the clarification reasoning.
 */
public final class QrCodeUrlBuilder {

    private static final String QR_SERVICE_BASE = \"https://api.qrserver.com/v1/create-qr-code/\";

    private QrCodeUrlBuilder() {
    }

    public static String buildQrImageUrl(String shortUrl) {
        if (shortUrl == null || shortUrl.isBlank()) {
            throw new IllegalArgumentException(\"shortUrl must not be blank\");
        }
        return QR_SERVICE_BASE + \"?size=200x200&data=\" + java.net.URLEncoder.encode(shortUrl, java.nio.charset.StandardCharsets.UTF_8);
    }
}
"""

_JAVA_QR_TEST_SNIPPET = """package com.example.urlshortener.service;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Generated by the orchestrator's Testing stage (ambiguous scenario).
 */
class QrCodeUrlBuilderTest {

    @Test
    void buildsUrlContainingEncodedShortUrl() {
        String result = QrCodeUrlBuilder.buildQrImageUrl(\"http://localhost:8080/aZ3kQ9x\");
        assertTrue(result.contains(\"data=\"));
        assertTrue(result.startsWith(\"https://api.qrserver.com\"));
    }

    @Test
    void rejectsBlankShortUrl() {
        assertThrows(IllegalArgumentException.class, () -> QrCodeUrlBuilder.buildQrImageUrl(\"\"));
    }
}
"""


class AgentClient:
    def __init__(self):
        self.mode = AGENT_MODE

    def run_stage(self, stage_name: str, requirement_text: str, context: dict,
                  simulate_failure: bool = False, scenario_type: str = "greenfield") -> dict:
        if simulate_failure:
            raise AgentExecutionError(
                f"Injected failure for stage '{stage_name}' (demo/testing use only)."
            )

        if self.mode == "real" and _client is not None:
            return self._run_real(stage_name, requirement_text, context)
        return self._run_simulated(stage_name, requirement_text, scenario_type)

    def _run_simulated(self, stage_name: str, requirement_text: str, scenario_type: str) -> dict:
        stage_builders = _SIMULATED_RESPONSES.get(stage_name)
        if stage_builders is None:
            raise AgentExecutionError(f"No simulated handler for stage '{stage_name}'")
        builder = stage_builders.get(scenario_type, stage_builders.get("greenfield"))
        result = builder(requirement_text)
        result["agent_mode"] = "simulated"
        return result

    def _run_real(self, stage_name: str, requirement_text: str, context: dict) -> dict:
        prompt = (
            f"You are the '{stage_name}' stage of a governed software-engineering orchestrator.\n"
            f"Requirement: {requirement_text}\n"
            f"Upstream context: {json.dumps(context, default=str)}\n\n"
            "Respond with ONLY a single JSON object appropriate for this stage's output artifact. "
            "No prose outside the JSON."
        )
        try:
            message = _client.messages.create(
                model="claude-sonnet-4-5",
                max_tokens=1500,
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(block.text for block in message.content if hasattr(block, "text"))
            result = json.loads(text)
        except Exception as exc:
            # Fail closed to the simulated path rather than crash the run —
            # the orchestrator's retry/rollback logic still applies on top.
            result = self._run_simulated(stage_name, requirement_text, "greenfield")
            result["agent_mode"] = "simulated_fallback"
            result["real_call_error"] = str(exc)
            return result
        result["agent_mode"] = "real"
        return result
