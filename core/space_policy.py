DEPARTMENT_SPACE_CODES = {"203", "204", "441", "443"}


def is_department_space(code: str | None) -> bool:
    """檢查是否為資管系管轄、開放於本系統申請借用的教室。"""
    return (code or "").strip() in DEPARTMENT_SPACE_CODES
