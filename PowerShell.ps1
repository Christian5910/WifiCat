# Obter senhas WiFi no Windows
function Get-WifiPasswords {
    $profiles = netsh wlan show profiles | Select-String "Todos os Perfis de Usuários" | ForEach-Object {
        $_.ToString().Split(":")[1].Trim()
    }
    
    $passwords = @{}
    
    foreach ($profile in $profiles) {
        try {
            $profileInfo = netsh wlan show profile name="$profile" key=clear
            $passwordLine = $profileInfo | Select-String "Conteúdo da Chave"
            
            if ($passwordLine) {
                $password = $passwordLine.ToString().Split(":")[1].Trim()
                $passwords[$profile] = $password
            } else {
                $passwords[$profile] = "Senha não encontrada"
            }
        } catch {
            $passwords[$profile] = "Erro ao obter senha"
        }
    }
    
    return $passwords
}

# Executar e exibir resultados
Write-Host "=== Senhas WiFi Salvas ===" -ForegroundColor Green
$results = Get-WifiPasswords

foreach ($result in $results.GetEnumerator()) {
    Write-Host "SSID: $($result.Key)" -ForegroundColor Yellow
    Write-Host "Senha: $($result.Value)" -ForegroundColor Cyan
    Write-Host "---"
}