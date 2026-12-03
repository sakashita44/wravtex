class WravtexError(Exception):
    exit_code = 1


class UsageError(WravtexError):
    exit_code = 2
