@{
    # Policy tập trung lỗi điều khiển/secret; parser kiểm syntax riêng cho mọi file.
    # Không áp style Windows PowerShell 5 như bắt BOM vào code chỉ hỗ trợ PowerShell 7.
    IncludeRules = @(
        'PSAvoidUsingInvokeExpression'
        'PSAvoidAssignmentToAutomaticVariable'
        'PSAvoidDefaultValueForMandatoryParameter'
        'PSAvoidUsingEmptyCatchBlock'
        'PSAvoidUsingPlainTextForPassword'
        'PSAvoidUsingConvertToSecureStringWithPlainText'
        'PSAvoidUsingUsernameAndPasswordParams'
        'PSAvoidUsingBrokenHashAlgorithms'
        'PSUseDeclaredVarsMoreThanAssignments'
        'PSUseApprovedVerbs'
    )
}
