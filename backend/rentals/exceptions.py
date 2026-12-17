from rest_framework.exceptions import APIException


class Conflict(APIException):
    status_code = 409
    default_detail = "The record changed during this request. Refresh and try again."
    default_code = "conflict"
