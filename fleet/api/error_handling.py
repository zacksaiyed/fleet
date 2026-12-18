from functools import wraps

import frappe


def handle_api_errors(function):
    """Log successful calls and propagate API failures to Frappe."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            result = function(*args, **kwargs)
            if isinstance(result, dict) and result.get("status") == "error":
                frappe.throw(result.get("message") or frappe._("Fleet API operation failed."))
            try:
                frappe.log_error(
                    title="Fleet API Success",
                    message=(
                        f"Endpoint: {function.__module__}.{function.__name__}\n"
                        "Status: Success"
                    ),
                    defer_insert=True,
                )
            except Exception:
                # Logging must not turn a successful operation into an API failure.
                pass
            return result
        except Exception as error:
            status_code = getattr(error, "http_status_code", 500) or 500
            if status_code >= 500:
                try:
                    frappe.log_error(
                        title=f"Fleet API Error ({status_code})",
                        message=(
                            f"Endpoint: {function.__module__}.{function.__name__}\n"
                            f"Status: {status_code}\n"
                            f"Error Type: {type(error).__name__}\n"
                            f"Message: {error}\n\n"
                            f"{frappe.get_traceback()}"
                        ),
                    )
                except Exception:
                    # A logging failure must not replace the original exception.
                    pass
            raise

    return wrapped
