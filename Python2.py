import subprocess
import sys
import os
import json
import platform
import sqlite3
import configparser
from pathlib import Path
import xml.etree.ElementTree as ET
from datetime import datetime
import getpass

class WiFiPasswordExtractor:
    def __init__(self):
        self.system = platform.system().lower()
        self.results = {}
        self.current_user = getpass.getuser()
    
    def run_command(self, cmd, shell=False):
        """Executa comando com tratamento de erro robusto"""
        try:
            result = subprocess.run(
                cmd, 
                shell=shell, 
                capture_output=True, 
                text=True,
                encoding='utf-8',
                errors='ignore',
                timeout=30
            )
            return result
        except Exception as e:
            return type('obj', (object,), {
                'returncode': 1, 
                'stdout': '', 
                'stderr': str(e)
            })()
    
    def check_permissions(self):
        """Verifica se tem permissões necessárias"""
        if self.system == 'windows':
            try:
                import ctypes
                return ctypes.windll.shell32.IsUserAnAdmin()
            except:
                return False
        
        elif self.system == 'linux':
            return os.geteuid() == 0
        
        elif self.system == 'darwin':
            try:
                result = self.run_command(['security', 'list-keychains'])
                return result.returncode == 0
            except:
                return False
        
        return False

    def windows_method_netsh(self):
        """Método principal Windows - netsh"""
        try:
            profiles_result = self.run_command(['netsh', 'wlan', 'show', 'profiles'])
            profiles = []
            
            for line in profiles_result.stdout.split('\n'):
                if 'Todos os Perfis de Usuários' in line:
                    profile = line.split(':')[1].strip()
                    profiles.append(profile)
            
            for profile in profiles:
                try:
                    profile_result = self.run_command([
                        'netsh', 'wlan', 'show', 'profile', 
                        f'name={profile}', 'key=clear'
                    ])
                    
                    password = None
                    for line in profile_result.stdout.split('\n'):
                        if 'Conteúdo da Chave' in line:
                            password = line.split(':')[1].strip()
                            break
                    
                    self.results[profile] = password or 'Não encontrada'
                    
                except Exception as e:
                    self.results[profile] = f'Erro: {str(e)}'
                    
            return len(profiles) > 0
        except Exception:
            return False
    
    def windows_method_registry(self):
        """Método alternativo Windows - Registry"""
        try:
            cmd = 'reg query "HKCU\\Software\\Microsoft\\Windows NT\\CurrentVersion\\NetworkList\\Signatures\\Unmanaged" /s'
            result = self.run_command(cmd, shell=True)
            
            if result.returncode == 0:
                lines = result.stdout.split('\n')
                for i, line in enumerate(lines):
                    if 'ProfileGuid' in line:
                        if i + 1 < len(lines):
                            ssid_line = lines[i + 1]
                            if 'Description' in ssid_line:
                                ssid = ssid_line.split('REG_SZ')[-1].strip()
                                if ssid not in self.results:
                                    self.results[ssid] = 'Registry - precisa netsh'
                return True
            return False
        except Exception:
            return False
    
    def windows_method_powershell(self):
        """Método PowerShell para Windows"""
        try:
            ps_script = '''
            $profiles = netsh wlan show profiles | Select-String "All User Profile" | ForEach-Object { 
                $_.ToString().Split(":")[1].Trim() 
            }
            $results = @{}
            foreach ($profile in $profiles) {
                try {
                    $password = (netsh wlan show profile name="$profile" key=clear | Select-String "Key Content").ToString().Split(":")[1].Trim()
                    $results[$profile] = $password
                } catch {
                    $results[$profile] = "Error"
                }
            }
            $results | ConvertTo-Json
            '''
            
            result = self.run_command(['powershell', '-Command', ps_script])
            if result.returncode == 0:
                data = json.loads(result.stdout)
                self.results.update(data)
                return True
            return False
        except Exception:
            return False
    
    def linux_method_nmcli(self):
        """Método NetworkManager no Linux"""
        try:
            result = self.run_command(['nmcli', '-t', '-f', 'NAME,SSID', 'connection', 'show'])
            if result.returncode != 0:
                result = self.run_command(['sudo', 'nmcli', '-t', '-f', 'NAME,SSID', 'connection', 'show'])
            
            connections = []
            for line in result.stdout.strip().split('\n'):
                if line:
                    parts = line.split(':')
                    if len(parts) >= 2:
                        connections.append(parts[0])
            
            for conn in connections:
                try:
                    secret_result = self.run_command(['nmcli', '-s', '-g', '802-11-wireless-security.psk', 'connection', 'show', conn])
                    if secret_result.returncode == 0 and secret_result.stdout.strip():
                        self.results[conn] = secret_result.stdout.strip()
                except Exception:
                    continue
                    
            return len(connections) > 0
        except Exception:
            return False
    
    def linux_method_wpa_supplicant(self):
        """Método wpa_supplicant files"""
        try:
            config_locations = [
                '/etc/wpa_supplicant/wpa_supplicant.conf',
                '/etc/NetworkManager/system-connections/',
                f'{Path.home()}/.config/wpa_supplicant/wpa_supplicant.conf',
                f'{Path.home()}/.wpa_supplicant.conf',
                '/run/wpa_supplicant/',
                '/var/lib/wpa_supplicant/',
            ]
            
            for location in config_locations:
                if os.path.exists(location):
                    if os.path.isdir(location):
                        self._parse_network_manager_dir(location)
                    else:
                        self._parse_wpa_supplicant_file(location)
            
            return len(self.results) > 0
        except Exception:
            return False
    
    def _parse_network_manager_dir(self, directory):
        """Analisa diretório do NetworkManager"""
        try:
            for filename in os.listdir(directory):
                filepath = os.path.join(directory, filename)
                if any(filename.endswith(ext) for ext in ['.nmconnection', '.conf']):
                    self._parse_nmconnection_file(filepath)
        except PermissionError:
            pass
    
    def _parse_nmconnection_file(self, filepath):
        """Analisa arquivo .nmconnection"""
        try:
            config = configparser.ConfigParser()
            config.read(filepath)
            
            if 'connection' in config and 'wifi-security' in config:
                ssid = config['connection'].get('id', '')
                psk = config['wifi-security'].get('psk', '')
                if ssid and psk:
                    self.results[ssid] = psk
        except Exception:
            pass
    
    def _parse_wpa_supplicant_file(self, filepath):
        """Analisa arquivo wpa_supplicant"""
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            current_ssid = None
            current_password = None
            
            for line in content.split('\n'):
                line = line.strip()
                if line.startswith('ssid='):
                    current_ssid = line.split('=')[1].strip('"')
                elif line.startswith('psk='):
                    current_password = line.split('=')[1].strip('"')
                    if current_ssid and current_password:
                        self.results[current_ssid] = current_password
                        current_ssid = None
                        current_password = None
                elif line.startswith('#psk='):
                    continue
        except Exception:
            pass
    
    def linux_method_dbus(self):
        """Método D-Bus para NetworkManager (mais moderno)"""
        try:
            dbus_script = '''
            import dbus
            import json
            
            try:
                bus = dbus.SystemBus()
                proxy = bus.get_object('org.freedesktop.NetworkManager', '/org/freedesktop/NetworkManager/Settings')
                settings = dbus.Interface(proxy, 'org.freedesktop.NetworkManager.Settings')
                
                connections = settings.ListConnections()
                results = {}
                
                for connection_path in connections:
                    conn_proxy = bus.get_object('org.freedesktop.NetworkManager', connection_path)
                    conn_interface = dbus.Interface(conn_proxy, 'org.freedesktop.NetworkManager.Settings.Connection')
                    settings = conn_interface.GetSettings()
                    
                    if '802-11-wireless' in settings:
                        ssid = ''.join(chr(b) for b in settings['802-11-wireless']['ssid'])
                        
                        if '802-11-wireless-security' in settings:
                            psk = settings['802-11-wireless-security'].get('psk', '')
                            if psk:
                                results[ssid] = psk
                
                print(json.dumps(results))
            except Exception as e:
                print("{}")
            '''
            
            result = self.run_command(['python3', '-c', dbus_script])
            if result.returncode == 0:
                data = json.loads(result.stdout)
                self.results.update(data)
                return True
            return False
        except Exception:
            return False
    
    def macos_method_keychain(self):
        """Método principal macOS - keychain"""
        try:
            result = self.run_command(['/usr/sbin/networksetup', '-listallhardwareports'])
            wifi_interface = None
            
            for line in result.stdout.split('\n'):
                if 'Wi-Fi' in line or 'AirPort' in line:
                    next_line = result.stdout.split('\n')[result.stdout.split('\n').index(line) + 1]
                    if 'Device' in next_line:
                        wifi_interface = next_line.split(': ')[1].strip()
                        break
            
            if wifi_interface:
                networks_result = self.run_command([
                    '/usr/sbin/networksetup', 
                    '-listpreferredwirelessnetworks', 
                    wifi_interface
                ])
                
                networks = []
                for line in networks_result.stdout.split('\n')[1:]:
                    if line.strip():
                        networks.append(line.strip())
                
                for network in networks:
                    try:
                        password_result = self.run_command([
                            'security', 
                            'find-generic-password', 
                            '-wa', network
                        ])
                        
                        if password_result.returncode == 0:
                            self.results[network] = password_result.stdout.strip()
                        else:
                            self.results[network] = 'Não encontrada (pode requerer permissões)'
                    except Exception as e:
                        self.results[network] = f'Erro: {str(e)}'
                
                return True
            return False
        except Exception:
            return False
    
    def macos_method_airport(self):
        """Método alternativo macOS - airport utility"""
        try:
            airport_paths = [
                '/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport',
                '/usr/sbin/airport'
            ]
            
            airport_cmd = None
            for path in airport_paths:
                if os.path.exists(path):
                    airport_cmd = path
                    break
            
            if airport_cmd:
                result = self.run_command([airport_cmd, '-I'])
                current_ssid = None
                
                for line in result.stdout.split('\n'):
                    if 'SSID' in line and 'BSSID' not in line:
                        current_ssid = line.split(':')[1].strip()
                        break
                
                if current_ssid:
                    password_result = self.run_command([
                        'security', 'find-generic-password', 
                        '-wa', current_ssid
                    ])
                    
                    if password_result.returncode == 0:
                        self.results[current_ssid] = password_result.stdout.strip()
                        return True
            return False
        except Exception:
            return False
    
    def detect_current_wifi(self):
        """Detecta WiFi conectado atualmente"""
        try:
            if self.system == 'windows':
                result = self.run_command(['netsh', 'wlan', 'show', 'interfaces'])
                for line in result.stdout.split('\n'):
                    if 'SSID' in line and 'BSSID' not in line:
                        return line.split(':')[1].strip()
            
            elif self.system == 'linux':
                result = self.run_command(['iwgetid', '-r'])
                if result.returncode == 0:
                    return result.stdout.strip()
                
                result = self.run_command(['nmcli', '-t', '-f', 'ACTIVE,SSID', 'dev', 'wifi'])
                for line in result.stdout.split('\n'):
                    if 'yes' in line:
                        return line.split(':')[1]
            
            elif self.system == 'darwin':
                result = self.run_command(['/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport', '-I'])
                for line in result.stdout.split('\n'):
                    if 'SSID' in line:
                        return line.split(':')[1].strip()
        
        except Exception:
            pass
        
        return None
    
    def get_custom_filepath(self, default_filename, file_type="txt"):
        """Obtém caminho personalizado do usuário"""
        try:
            print(f"\n📂 Nome de arquivo padrão: {default_filename}")
            print("💡 Exemplos de caminhos:")
            print("   - meu_arquivo.txt (salva na pasta atual)")
            print("   - C:/Users/SeuNome/Documentos/senhas_wifi.txt")
            print("   - /home/usuario/Downloads/minhas_senhas.txt")
            print("   - ../senhas_salvas/ (usa nome padrão na pasta 'senhas_salvas')")
            
            custom_path = input("\n🗺️ Digite o caminho desejado: ").strip()
            
            if not custom_path:
                print("⚠️  Usando nome padrão...")
                return default_filename
            
            # Se o usuário digitou apenas um diretório, adiciona o nome do arquivo
            if custom_path.endswith('/') or custom_path.endswith('\\') or os.path.isdir(custom_path):
                custom_path = os.path.join(custom_path, default_filename)
            
            # Garante a extensão correta
            if file_type == "txt" and not custom_path.endswith('.txt'):
                custom_path += '.txt'
            elif file_type == "json" and not custom_path.endswith('.json'):
                custom_path += '.json'
            
            # Verifica se o diretório existe
            directory = os.path.dirname(custom_path)
            if directory and not os.path.exists(directory):
                print(f"📁 Diretório não existe: {directory}")
                create_dir = input("❓ Criar este diretório? (s/N): ").lower()
                if create_dir in ['s', 'sim', 'y', 'yes']:
                    try:
                        os.makedirs(directory, exist_ok=True)
                        print(f"✅ Diretório criado: {directory}")
                    except Exception as e:
                        print(f"❌ Erro ao criar diretório: {e}")
                        return None
                else:
                    return None
            
            return custom_path
            
        except KeyboardInterrupt:
            print("\n⏹️ Operação cancelada.")
            return None
        except Exception as e:
            print(f"❌ Erro ao processar caminho: {str(e)}")
            return None
    
    def save_results(self, file_type="txt"):
        """Salva resultados em arquivo com caminho personalizado"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        if file_type == "txt":
            default_filename = f"wifi_passwords_{self.system}_{timestamp}.txt"
        else:
            default_filename = f"wifi_passwords_{self.system}_{timestamp}.json"
        
        print(f"\n💾 SALVAR COMO {file_type.upper()}")
        print("1. Salvar no diretório atual com nome padrão")
        print("2. Escolher caminho personalizado")
        print("3. Cancelar")
        
        try:
            choice = input("\n🎯 Escolha uma opção (1-3): ").strip()
            
            if choice == '1':
                filepath = default_filename
            elif choice == '2':
                filepath = self.get_custom_filepath(default_filename, file_type)
                if not filepath:
                    return False
            else:
                print("❌ Salvamento cancelado.")
                return False
            
            # Salva o arquivo
            if file_type == "txt":
                success = self._save_as_txt(filepath)
            else:
                success = self._save_as_json(filepath)
            
            if success:
                absolute_path = os.path.abspath(filepath)
                file_size = os.path.getsize(filepath)
                print(f"✅ Arquivo salvo com sucesso!")
                print(f"📁 Local: {absolute_path}")
                print(f"📊 Tamanho: {file_size} bytes")
                
                # Oferece para abrir o arquivo/diretório
                if self.system == 'windows':
                    open_file = input("\n🔍 Abrir local do arquivo? (s/N): ").lower()
                    if open_file in ['s', 'sim', 'y', 'yes']:
                        os.system(f'explorer /select,"{absolute_path}"')
                
                return True
            return False
            
        except KeyboardInterrupt:
            print("\n⏹️ Salvamento cancelado.")
            return False
        except Exception as e:
            print(f"❌ Erro ao salvar: {str(e)}")
            return False
    
    def _save_as_txt(self, filepath):
        """Salva resultados como arquivo de texto"""
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write("=== SENHAS WiFi SALVAS ===\n")
                f.write(f"Sistema: {platform.system()}\n")
                f.write(f"Usuário: {self.current_user}\n")
                f.write(f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}\n")
                f.write(f"Total de redes: {len(self.results)}\n")
                f.write("=" * 50 + "\n\n")
                
                for ssid, password in self.results.items():
                    f.write(f"SSID: {ssid}\n")
                    f.write(f"SENHA: {password}\n")
                    f.write("-" * 30 + "\n")
            
            return True
        except Exception as e:
            print(f"❌ Erro ao salvar TXT: {str(e)}")
            return False
    
    def _save_as_json(self, filepath):
        """Salva resultados como JSON"""
        try:
            data = {
                "metadata": {
                    "system": platform.system(),
                    "user": self.current_user,
                    "timestamp": datetime.now().isoformat(),
                    "total_networks": len(self.results)
                },
                "networks": self.results
            }
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            return True
        except Exception as e:
            print(f"❌ Erro ao salvar JSON: {str(e)}")
            return False
    
    def show_save_menu(self):
        """Exibe menu completo de salvamento"""
        if not self.results:
            print("❌ Nenhum resultado para salvar.")
            return
        
        while True:
            print("\n" + "="*50)
            print("💾 MENU DE SALVAMENTO")
            print("="*50)
            print("1. Salvar como arquivo de texto (.txt)")
            print("2. Salvar como JSON (.json)")
            print("3. Salvar em ambos os formatos")
            print("4. Exibir resultados novamente")
            print("5. Sair sem salvar")
            print("="*50)
            
            try:
                choice = input("\n🎯 Escolha uma opção (1-5): ").strip()
                
                if choice == '1':
                    self.save_results("txt")
                elif choice == '2':
                    self.save_results("json")
                elif choice == '3':
                    self.save_results("txt")
                    self.save_results("json")
                elif choice == '4':
                    self.display_results()
                elif choice == '5':
                    print("👋 Saindo...")
                    break
                else:
                    print("❌ Opção inválida. Tente novamente.")
                
                # Pergunta se quer fazer outra operação
                if choice in ['1', '2', '3']:
                    continue_ops = input("\n🔄 Fazer outra operação? (s/N): ").lower()
                    if continue_ops not in ['s', 'sim', 'y', 'yes']:
                        break
                elif choice == '4':
                    continue
                else:
                    break
                    
            except KeyboardInterrupt:
                print("\n⏹️ Operação cancelada.")
                break
            except Exception as e:
                print(f"❌ Erro no menu: {str(e)}")
    
    def display_results(self):
        """Exibe resultados formatados"""
        if not self.results:
            print("❌ Nenhum resultado para exibir.")
            return
        
        print(f"\n📊 RESULTADOS ENCONTRADOS ({len(self.results)} redes):")
        print("="*60)
        for i, (ssid, password) in enumerate(self.results.items(), 1):
            print(f"{i:2d}. 📶 {ssid}")
            print(f"    🔑 {password}")
            if i < len(self.results):
                print("    " + "─" * 40)
    
    def extract_all(self):
        """Executa todos os métodos disponíveis para o sistema"""
        print(f"=== Extração de Senhas WiFi - {platform.system()} ===\n")
        
        # Verifica permissões
        if not self.check_permissions():
            print("⚠️  Aviso: Permissões limitadas detectadas.")
            print("💡 Alguns métodos podem não funcionar completamente.")
            print("   Execute como administrador/root para melhores resultados.\n")
        
        current_wifi = self.detect_current_wifi()
        if current_wifi:
            print(f"📶 WiFi conectado atualmente: {current_wifi}\n")
        
        methods = []
        
        if self.system == 'windows':
            methods = [
                ('Netsh (Principal)', self.windows_method_netsh),
                ('PowerShell', self.windows_method_powershell),
                ('Registry', self.windows_method_registry),
            ]
        
        elif self.system == 'linux':
            methods = [
                ('NetworkManager (nmcli)', self.linux_method_nmcli),
                ('D-Bus', self.linux_method_dbus),
                ('Arquivos Config', self.linux_method_wpa_supplicant),
            ]
        
        elif self.system == 'darwin':
            methods = [
                ('Keychain (Principal)', self.macos_method_keychain),
                ('AirPort Utility', self.macos_method_airport),
            ]
        
        # Executa métodos em sequência
        successful_methods = 0
        for method_name, method_func in methods:
            print(f"🔄 Tentando método: {method_name}")
            original_count = len(self.results)
            
            if method_func():
                new_count = len(self.results) - original_count
                print(f"✅ {method_name}: encontrou {new_count} redes")
                successful_methods += 1
            else:
                print(f"❌ {method_name}: falhou")
            
            print()
        
        return self.results, successful_methods

def main():
    """Função principal"""
    extractor = WiFiPasswordExtractor()
    
    try:
        results, successful_methods = extractor.extract_all()
        
        if results:
            print("🎉 EXTRAÇÃO CONCLUÍDA!")
            print(f"📊 Métodos bem-sucedidos: {successful_methods}")
            print(f"📊 Total de redes encontradas: {len(results)}\n")
            
            extractor.display_results()
            
            # Menu de salvamento
            extractor.show_save_menu()
        
        else:
            print("❌ Nenhuma senha WiFi foi encontrada.")
            print("💡 Possíveis causas:")
            print("   - Sem permissões administrativas")
            print("   - Nenhuma rede WiFi salva")
            print("   - Sistema operacional não suportado")
            print("   - Firewall/antivírus bloqueando")
    
    except KeyboardInterrupt:
        print("\n⏹️ Operação cancelada pelo usuário")
    except Exception as e:
        print(f"💥 Erro crítico: {str(e)}")

if __name__ == "__main__":
    main()