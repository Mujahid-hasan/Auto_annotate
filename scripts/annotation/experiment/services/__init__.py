"""Service adapters: one client per external service (services.md)."""


class ServiceError(RuntimeError):
    """An external service call failed; the message names the URL.

    Raised for an HTTP error status, a timeout, a connection that is
    still down after the client's one retry, or a reply that is not the
    documented JSON. Callers treat it as a service failure (error rule
    E1), never as "no boxes".
    """
