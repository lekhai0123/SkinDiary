Describe 'Project logon startup contract' {
    BeforeAll {
        $script:SetupScript = Get-Content (Join-Path $PSScriptRoot '..\setup-project-autostart.ps1') -Raw
        $script:LogonScript = Get-Content (Join-Path $PSScriptRoot '..\start-project-at-logon.ps1') -Raw
    }

    It 'registers only an interactive limited-privilege task for the current user' {
        $script:SetupScript | Should Match 'New-ScheduledTaskPrincipal -UserId \$userId -LogonType Interactive -RunLevel Limited'
        $script:SetupScript | Should Match 'New-ScheduledTaskTrigger -AtLogOn -User \$userId'
    }

    It 'checks ownership against the exact project startup script before replacing a task' {
        $script:SetupScript | Should Match '\$expectedArgument = "\*-File.*\$startupScript'
        $script:SetupScript | Should Match 'Refusing to replace task'
        $script:SetupScript | Should Match 'MultipleInstances IgnoreNew'
    }

    It 'waits for user services then calls the standard project launcher' {
        $script:LogonScript | Should Match 'Start-Sleep -Seconds 30'
        $script:LogonScript | Should Match 'Join-Path \$PSScriptRoot ''start-project.ps1'''
        $script:LogonScript | Should Match 'exit 1'
    }

    It 'keeps LM Studio user-managed instead of trying to start a model automatically' {
        $script:LogonScript | Should Not Match 'lms load|lms server start|lmstudio'
    }
}
