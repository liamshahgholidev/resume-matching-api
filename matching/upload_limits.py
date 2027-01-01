from django.core.files.uploadhandler import FileUploadHandler, StopUpload
from django.http import JsonResponse

from .extraction import MAX_UPLOAD


class BoundedUploadHandler(FileUploadHandler):
    """Reject oversized multipart file streams before temp-file storage."""
    def new_file(self, *args, **kwargs):
        super().new_file(*args, **kwargs)
        self.received = 0

    def receive_data_chunk(self, raw_data, start):
        self.received += len(raw_data)
        if self.received > MAX_UPLOAD:
            raise StopUpload(connection_reset=True)
        return raw_data

    def file_complete(self, file_size):
        return None


class RequestSizeLimitMiddleware:
    """Fast reject declared oversized requests; deployment also needs an edge body limit."""
    MAX_REQUEST = MAX_UPLOAD + 256 * 1024

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in {"POST", "PUT", "PATCH"}:
            raw_length = request.META.get("CONTENT_LENGTH")
            if raw_length:
                try:
                    length = int(raw_length)
                except ValueError:
                    return JsonResponse({"detail": "Invalid request length."}, status=400)
                if length < 0:
                    return JsonResponse({"detail": "Invalid request length."}, status=400)
                if length > self.MAX_REQUEST:
                    return JsonResponse({"detail": "Request exceeds upload limit."}, status=413)
        return self.get_response(request)
