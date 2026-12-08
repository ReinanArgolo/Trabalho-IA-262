#!/usr/bin/env bash
# Prepara e executa a apresentação local d'A Segunda Parada.
set -Eeuo pipefail

raiz=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd -- "$raiz"
dados="$raiz/output/apresentacao-local"
porta_inicial=8000
so_offline=false
abrir_browser=true
pids=()

falhar() {
    printf 'Erro: %s\n' "$*" >&2
    exit 1
}

while (($#)); do
    case "$1" in
        --offline) so_offline=true ;;
        --sem-abrir) abrir_browser=false ;;
        --porta)
            (($# > 1)) || falhar "Informe o número após --porta."
            porta_inicial=$2
            shift
            ;;
        -h|--help)
            printf 'Uso: %s [--offline] [--sem-abrir] [--porta N]\n' "${0##*/}"
            exit 0
            ;;
        *) falhar "Opção desconhecida: $1. Use --help." ;;
    esac
    shift
done

[[ "$porta_inicial" =~ ^[1-9][0-9]{0,4}$ ]] &&
    ((porta_inicial >= 1024 && porta_inicial <= 65535)) ||
    falhar "Escolha uma porta entre 1024 e 65535."

mkdir -p -- "$dados"

encerrar() {
    if (("${#pids[@]}")); then
        kill -- "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
}
trap encerrar EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

instalar_sistema() {
    local fedora=$1 debian=$2
    local -a elevar=() pacotes=()
    if ((EUID != 0)); then
        command -v sudo >/dev/null || falhar "sudo é necessário para instalar $fedora."
        elevar=(sudo)
    fi
    if command -v dnf >/dev/null; then
        read -r -a pacotes <<< "$fedora"
        "${elevar[@]}" dnf install -y "${pacotes[@]}"
    elif command -v apt-get >/dev/null; then
        read -r -a pacotes <<< "$debian"
        "${elevar[@]}" apt-get update
        "${elevar[@]}" apt-get install -y "${pacotes[@]}"
    else
        falhar "Não encontrei dnf nem apt-get para instalar $fedora."
    fi
}

if ! command -v python3 >/dev/null; then
    instalar_sistema 'python3 python3-pip' 'python3 python3-venv'
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
    falhar "O projeto precisa de Python 3.11 ou superior."

node_disponivel() {
    command -v node >/dev/null && command -v npm >/dev/null &&
        node -e 'const [m,n]=process.versions.node.split(".").map(Number);
                 process.exit((m===20&&n>=19)||(m===22&&n>=12)||m>22 ? 0 : 1);'
}

instalar_node_local() (
    local versao=22.23.5 arquitetura pacote temporario
    case "$(uname -m)" in
        x86_64) arquitetura=x64 ;;
        aarch64|arm64) arquitetura=arm64 ;;
        *) falhar "Instale um Node.js compatível com a arquitetura $(uname -m)." ;;
    esac
    [[ "$(uname -s)" == Linux ]] || falhar "O instalador automático de Node é para Linux."
    pacote="node-v$versao-linux-$arquitetura"
    if [[ ! -x "$dados/$pacote/bin/node" ]]; then
        if ! command -v curl >/dev/null || ! command -v tar >/dev/null ||
            ! command -v xz >/dev/null || ! command -v sha256sum >/dev/null; then
            instalar_sistema 'curl tar xz coreutils' 'curl tar xz-utils coreutils' >&2 ||
                falhar "Não consegui preparar as ferramentas para baixar o Node.js."
        fi
        temporario=$(mktemp -d "$dados/node.XXXXXX") || falhar "Não consegui criar a pasta temporária."
        trap 'rm -rf -- "$temporario"' EXIT
        cd -- "$temporario" || falhar "Não consegui acessar a pasta temporária."
        curl -fsSL --retry 2 --connect-timeout 15 \
            "https://nodejs.org/dist/v$versao/$pacote.tar.xz" -o "$pacote.tar.xz" ||
            falhar "Não consegui baixar o Node.js."
        curl -fsSL --retry 2 --connect-timeout 15 \
            "https://nodejs.org/dist/v$versao/SHASUMS256.txt" -o SHASUMS256.txt ||
            falhar "Não consegui baixar o manifesto do Node.js."
        awk -v arquivo="$pacote.tar.xz" '$2 == arquivo {print}' SHASUMS256.txt |
            sha256sum --check --status || falhar "A verificação do pacote do Node.js falhou."
        tar -xJf "$pacote.tar.xz" || falhar "Não consegui extrair o Node.js."
        mv -T -- "$pacote" "$dados/$pacote" || falhar "Não consegui salvar o Node.js local."
    fi
    printf '%s\n' "$dados/$pacote/bin"
)

if ! node_disponivel; then
    printf 'Preparando o Node.js local...\n'
    node_local=$(instalar_node_local) || falhar "Não consegui instalar o Node.js local."
    export PATH="$node_local:$PATH"
    node_disponivel || falhar "O Node.js ou o npm não está disponível."
fi

if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    printf 'Criando o ambiente Python...\n'
    if ! python3 -m venv .venv; then
        instalar_sistema 'python3 python3-pip' 'python3 python3-venv'
        python3 -m venv .venv
    fi
fi
python="$raiz/.venv/bin/python"
"$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
    falhar "O ambiente .venv existente usa Python anterior a 3.11."

if ! "$python" - <<'PY'
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

for linha in Path("requirements.txt").read_text().splitlines():
    if not linha.strip() or linha.lstrip().startswith("#"):
        continue
    pacote, separador, esperada = linha.strip().partition("==")
    if not separador:
        raise SystemExit(1)
    try:
        instalada = version(re.split(r"\[", pacote, maxsplit=1)[0])
    except PackageNotFoundError:
        raise SystemExit(1) from None
    if instalada != esperada:
        raise SystemExit(1)
PY
then
    printf 'Instalando dependências Python...\n'
    "$python" -m pip install --disable-pip-version-check -r requirements.txt
fi

assinatura_frontend=$( { node --version; sha256sum frontend/package{,-lock}.json; } | sha256sum)
if [[ ! -x frontend/node_modules/.bin/vite || ! -f "$dados/npm.sha" ]] ||
    [[ $(<"$dados/npm.sha") != "$assinatura_frontend" ]]; then
    printf 'Instalando dependências do front-end...\n'
    npm --prefix frontend ci --no-audit --no-fund
    printf '%s\n' "$assinatura_frontend" > "$dados/npm.sha"
fi
npm --prefix frontend run build

if [[ ! -e .env ]]; then
    (umask 077; set -o noclobber; cat .env.example > .env)
fi

porta_livre() {
    "$python" - "$1" <<'PY'
import socket
import sys

inicio = int(sys.argv[1])
for porta in range(inicio, min(inicio + 100, 65536)):
    with socket.socket() as teste:
        try:
            teste.bind(("127.0.0.1", porta))
        except OSError:
            continue
    print(porta)
    break
else:
    raise SystemExit("Não há porta local livre no intervalo consultado.")
PY
}

iniciar() {
    local porta=$1 modo=$2 log="$dados/$2.log" pid
    local -a opcoes=()
    [[ "$modo" != offline ]] || opcoes=(--offline)
    FONTE_PRECOS=simulado ATUALIZAR_PRECOS=0 "$python" -m exemplos.demo_apresentacao \
        --port "$porta" "${opcoes[@]}" > "$log" 2>&1 &
    pid=$!
    pids+=("$pid")

    if ! "$python" - "$porta" "$pid" <<'PY'
import os
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

porta, pid = map(int, sys.argv[1:])
prazo = time.monotonic() + 20
while time.monotonic() < prazo:
    try:
        os.kill(pid, 0)
        with urlopen(f"http://127.0.0.1:{porta}/", timeout=1) as resposta:
            if resposta.status == 200 and b"Modo de demonstra" in resposta.read():
                break
    except ProcessLookupError:
        raise SystemExit(1) from None
    except (URLError, TimeoutError):
        time.sleep(0.2)
else:
    raise SystemExit(1)
PY
    then
        falhar "O modo $modo não iniciou. Veja $log."
    fi
}

porta=$(porta_livre "$porta_inicial") || falhar "Libere uma porta local e tente novamente."
url_principal="http://127.0.0.1:$porta/"
if ! "$so_offline" && "$python" - <<'PY'
import os
from dotenv import load_dotenv

load_dotenv(".env", interpolate=False)
raise SystemExit(not bool(os.environ.get("GEMINI_API_KEY", "").strip()))
PY
then
    iniciar "$porta" gemini
    printf '\nApresentação com Gemini: %s\n' "$url_principal"
    porta_reserva=$(porta_livre "$((porta + 1))") || falhar "Não há porta para a sessão de reserva."
    iniciar "$porta_reserva" offline
    printf 'Reserva sem Gemini:      http://127.0.0.1:%s/\n' "$porta_reserva"
else
    iniciar "$porta" offline
    printf '\nApresentação offline:    %s\n' "$url_principal"
    if ! "$so_offline"; then
        printf 'Para usar o Gemini, configure GEMINI_API_KEY no .env local e execute novamente.\n'
    fi
fi

printf 'Preços fictícios. Mantenha este terminal aberto; Ctrl+C encerra a apresentação.\n'
if "$abrir_browser" && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && command -v xdg-open >/dev/null; then
    xdg-open "$url_principal" >/dev/null 2>&1 &
fi
wait -n "${pids[@]}" || falhar "Um dos servidores parou. Veja os logs em $dados."
