import subprocess
import sys
import os

def get_windows_wifi_passwords():
    """Obtém senhas WiFi no Windows"""
    try:
        # Lista redes salvas
        profiles_result = subprocess.run(['netsh', 'wlan', 'show', 'profiles'], 
                                       capture_output=True, text=True, encoding='utf-8')
        
        profiles = []
        for line in profiles_result.stdout.split('\n'):
            if 'Todos os Perfis de Usuários' in line:
                profile = line.split(':')[1].strip()
                profiles.append(profile)
        
        passwords = {}
        for profile in profiles:
            try:
                # Obtém detalhes do perfil incluindo a senha
                profile_result = subprocess.run([
                    'netsh', 'wlan', 'show', 'profile', 
                    f'name={profile}', 'key=clear'
                ], capture_output=True, text=True, encoding='utf-8')
                
                for line in profile_result.stdout.split('\n'):
                    if 'Conteúdo da Chave' in line:
                        password = line.split(':')[1].strip()
                        passwords[profile] = password
                        break
            except Exception as e:
                passwords[profile] = f'Erro: {str(e)}'
        
        return passwords
    except Exception as e:
        return {'Erro': f'Falha no Windows: {str(e)}'}

def get_linux_wifi_passwords():
    """Obtém senhas WiFi no Linux"""
    try:
        # Tenta usar NetworkManager
        try:
            result = subprocess.run([
                'sudo', 'nmcli', '-s', '-g', 'name,secrets', 'connection', 'show'
            ], capture_output=True, text=True)
            
            if result.returncode == 0:
                passwords = {}
                lines = result.stdout.strip().split('\n')
                for line in lines:
                    if 'psk:' in line:
                        parts = line.split(':')
                        if len(parts) >= 2:
                            ssid = parts[0]
                            password = parts[1].split('psk:')[1]
                            passwords[ssid] = password
                return passwords
        except:
            pass
        
        # Fallback para arquivos do wpa_supplicant
        try:
            config_files = [
                '/etc/wpa_supplicant/wpa_supplicant.conf',
                '/etc/NetworkManager/system-connections/',
                f'{os.path.expanduser("~")}/.config/wpa_supplicant/wpa_supplicant.conf'
            ]
            
            passwords = {}
            for config_file in config_files:
                if os.path.exists(config_file):
                    if os.path.isdir(config_file):
                        # Diretório do NetworkManager
                        for file in os.listdir(config_file):
                            if file.endswith('.nmconnection'):
                                filepath = os.path.join(config_file, file)
                                try:
                                    with open(filepath, 'r') as f:
                                        content = f.read()
                                        for line in content.split('\n'):
                                            if 'psk=' in line and not line.startswith('#'):
                                                password = line.split('=')[1].strip().strip('"')
                                                ssid = file.replace('.nmconnection', '')
                                                passwords[ssid] = password
                                except:
                                    continue
                    else:
                        # Arquivo wpa_supplicant
                        with open(config_file, 'r') as f:
                            content = f.read()
                            current_ssid = None
                            for line in content.split('\n'):
                                if 'ssid=' in line and not line.startswith('#'):
                                    current_ssid = line.split('=')[1].strip().strip('"')
                                elif 'psk=' in line and current_ssid and not line.startswith('#'):
                                    password = line.split('=')[1].strip().strip('"')
                                    passwords[current_ssid] = password
                                    current_ssid = None
            
            return passwords
        except Exception as e:
            return {'Erro': f'Falha no Linux: {str(e)}'}
            
    except Exception as e:
        return {'Erro': f'Falha geral no Linux: {str(e)}'}

def get_macos_wifi_passwords():
    """Obtém senhas WiFi no macOS"""
    try:
        # Lista redes salvas
        networks_result = subprocess.run([
            'networksetup', '-listpreferredwirelessnetworks', 'en0'
        ], capture_output=True, text=True)
        
        networks = []
        for line in networks_result.stdout.split('\n')[1:]:  # Pula a primeira linha
            if line.strip():
                networks.append(line.strip())
        
        passwords = {}
        for network in networks:
            try:
                # Obtém senha do keychain
                password_result = subprocess.run([
                    'security', 'find-generic-password', 
                    '-wa', network
                ], capture_output=True, text=True)
                
                if password_result.returncode == 0:
                    passwords[network] = password_result.stdout.strip()
                else:
                    passwords[network] = 'Não encontrada'
                    
            except Exception as e:
                passwords[network] = f'Erro: {str(e)}'
        
        return passwords
    except Exception as e:
        return {'Erro': f'Falha no macOS: {str(e)}'}

def main():
    """Função principal com fallbacks"""
    print("=== Obter Senhas WiFi Salvas ===\n")
    
    if sys.platform == "win32":
        print("Sistema: Windows")
        passwords = get_windows_wifi_passwords()
        
    elif sys.platform == "darwin":
        print("Sistema: macOS")
        passwords = get_macos_wifi_passwords()
        
    elif sys.platform.startswith("linux"):
        print("Sistema: Linux")
        passwords = get_linux_wifi_passwords()
        
    else:
        print(f"Sistema não suportado: {sys.platform}")
        return
    
    # Exibe resultados
    if passwords:
        print("\nRedes WiFi e Senhas:")
        print("-" * 40)
        for ssid, password in passwords.items():
            print(f"SSID: {ssid}")
            print(f"Senha: {password}")
            print("-" * 40)
    else:
        print("Nenhuma senha WiFi encontrada.")

if __name__ == "__main__":
    main()