#!/bin/bash

# Script para obter senhas WiFi em Linux/macOS

get_linux_wifi_passwords() {
    echo "Sistema: Linux"
    echo "=== Tentando obter senhas WiFi ==="
    
    # Método 1: NetworkManager
    if command -v nmcli &> /dev/null; then
        echo "Método: NetworkManager (nmcli)"
        sudo nmcli -s -g name,secrets connection show | while IFS= read -r line; do
            if [[ $line == *"psk:"* ]]; then
                ssid=$(echo "$line" | cut -d: -f1)
                password=$(echo "$line" | grep -o 'psk:[^:]*' | cut -d: -f2)
                echo "SSID: $ssid"
                echo "Senha: $password"
                echo "---"
            fi
        done
        return 0
    fi
    
    # Método 2: wpa_supplicant
    echo "Método: wpa_supplicant"
    config_files=(
        "/etc/wpa_supplicant/wpa_supplicant.conf"
        "$HOME/.config/wpa_supplicant/wpa_supplicant.conf"
    )
    
    for config_file in "${config_files[@]}"; do
        if [[ -f "$config_file" ]]; then
            echo "Arquivo: $config_file"
            while IFS= read -r line; do
                if [[ $line =~ ^ssid= ]]; then
                    ssid=$(echo "$line" | cut -d= -f2 | tr -d '"')
                elif [[ $line =~ ^psk= ]] && [[ -n $ssid ]]; then
                    password=$(echo "$line" | cut -d= -f2 | tr -d '"')
                    echo "SSID: $ssid"
                    echo "Senha: $password"
                    echo "---"
                    ssid=""
                fi
            done < "$config_file"
        fi
    done
}

get_macos_wifi_passwords() {
    echo "Sistema: macOS"
    echo "=== Obtendo senhas WiFi ==="
    
    # Lista redes salvas
    networks=$(networksetup -listpreferredwirelessnetworks en0 | tail -n +2)
    
    while IFS= read -r network; do
        network=$(echo "$network" | xargs)
        if [[ -n "$network" ]]; then
            echo "SSID: $network"
            password=$(security find-generic-password -wa "$network" 2>/dev/null)
            if [[ -n "$password" ]]; then
                echo "Senha: $password"
            else
                echo "Senha: Não encontrada ou acesso negado"
            fi
            echo "---"
        fi
    done <<< "$networks"
}

# Detecta o sistema operacional
case "$(uname -s)" in
    Linux*)     get_linux_wifi_passwords ;;
    Darwin*)    get_macos_wifi_passwords ;;
    *)          echo "Sistema não suportado" ;;
esac