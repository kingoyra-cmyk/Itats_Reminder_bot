"""Priority from remaining hours, independent of user estimates."""
LABELS = ("Low", "Medium", "High", "Mendesak")


def level(hours):
    if hours <= 0:
        return None
    if hours < 1:
        return 3
    if hours < 24:
        return 2
    return 1 if hours <= 72 else 0


def label(hours):
    index = level(hours)
    return "Lewat tenggat" if index is None else LABELS[index]
