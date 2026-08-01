# -*- coding: utf-8 -*-
"""业务异常。界面层捕获后转成面向用户的中文提示。"""


class AppError(Exception):
    """所有业务异常基类，message 必须是用户可读中文。"""


class ValidationError(AppError):
    pass


class QuestionBankError(AppError):
    pass


class PackageError(AppError):
    """导出/导入包相关错误。"""


class DuplicatePackageError(PackageError):
    pass


class BrokenPackageError(PackageError):
    pass


class VersionMismatchError(PackageError):
    pass


class UnknownEmployeeError(PackageError):
    pass


class ConfigError(AppError):
    pass
