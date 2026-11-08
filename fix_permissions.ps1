$acl = Get-Acl 'ssh.json'
$acl.SetAccessRuleProtection($true, $false)
$rule = New-Object System.Security.AccessControl.FileSystemAccessRule([System.Security.Principal.WindowsIdentity]::GetCurrent().Name, 'Read', 'Allow')
$acl.SetAccessRule($rule)
Set-Acl 'ssh.json' $acl
Write-Host "Permissions fixed"
