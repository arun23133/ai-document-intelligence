class DocIntelError(Exception):
    status = 400


class ValidationError(DocIntelError):
    status = 422


class NotFoundError(DocIntelError):
    status = 404


class ConflictError(DocIntelError):
    status = 409
