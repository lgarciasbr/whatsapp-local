<!-- SPDX-FileCopyrightText: 2026 Leandro Garcia -->
<!-- SPDX-License-Identifier: MIT -->
# Instalação guiada por IA (candidata a testes)

O usuário pode passar o link deste repositório a uma IA **que tenha acesso ao terminal da máquina dele**. Uma IA só de chat pode orientar, mas não executar a instalação. O agente deve seguir este roteiro, confirmar instalações/downloads e participação no pareamento, e testar antes de dizer que terminou.

Não depende de Orca ou de outro aplicativo. Não envia mensagens. A coleta mantém o banco; a transcrição/exportação acontece quando o usuário pedir (ou se ele escolher agendar sync de uma lista).

## 1. Identificar o ambiente

- Descubra Windows nativo, macOS ou distribuição Linux e arquitetura. No Windows use PowerShell e Python nativos, **não WSL** para instalar a tarefa do Windows.
- Procure Git, Python 3.9+, ffmpeg, ffprobe, whisper-cli e wacli antes de instalar. Reutilize o que já funciona. Não atualize pacotes/sessões do usuário sem necessidade.
- Escolha uma pasta permanente para o clone: o agendamento guarda caminhos absolutos. Não use pasta temporária, não mova o clone depois.
- Ainda estamos coletando testes reais de instalação, principalmente Windows/Linux. Se um passo não funcionar, registre o erro e pare nesse passo; não finja que outro caminho foi validado.

## 2. Instalar dependências com autorização

### macOS

Com Homebrew já disponível:

```sh
brew install python git ffmpeg whisper-cpp
brew install openclaw/tap/wacli
```

Se Homebrew não existir, explique e peça autorização para instalá-lo pelo site oficial antes de continuar. Não use sudo nem peça Acesso Total ao Disco para Python. A fonte Desktop pode exigir permissão no terminal; o app do agendamento recebe sua própria permissão quando o macOS solicitar.

### Linux

Em Debian/Ubuntu, com autorização para usar o gerenciador de pacotes:

```sh
sudo apt-get update
sudo apt-get install python3 git ffmpeg cmake build-essential
```

Em outra distribuição, use os pacotes correspondentes. Para whisper.cpp sem pacote da distribuição:

```sh
git clone --depth 1 --branch v1.9.6 https://github.com/ggml-org/whisper.cpp.git ~/whisper.cpp
cmake -S ~/whisper.cpp -B ~/whisper.cpp/build -DGGML_CUDA=OFF
cmake --build ~/whisper.cpp/build --config Release --parallel
```

Preserve a pasta do build e suas bibliotecas. Aponte `whisper.executavel` para o binário real em `build/bin/` se ele não estiver no PATH. Não substitua uma pasta ~/whisper.cpp existente sem conferir.

Para wacli use `brew install openclaw/tap/wacli` se Homebrew já estiver instalado; senão siga https://wacli.sh/install.html para obter a release correspondente à arquitetura. Confira SHA-256 contra o digest/checksums da release oficial antes de extrair. Não compile uma versão sem FTS5 por engano. Instale o binário numa pasta permanente e acessível ao usuário.

Precisa de systemd **de usuário** ou crontab instalado. Se não houver nenhum, instale o serviço/pacote adequado e confirme que está ativo. Não crie um serviço root.

### Windows nativo (x64)

Se winget existir, aprove cada instalação necessária:

```powershell
winget install --exact --id Git.Git
winget install --exact --id Python.Python.3.13
winget install --exact --id Gyan.FFmpeg
winget install --exact --id Kitware.CMake
```

Para compilar whisper.cpp, se ainda não houver um whisper-cli nativo funcional, instale as ferramentas C++ (download grande; peça autorização):

```powershell
winget install --exact --id Microsoft.VisualStudio.2022.BuildTools --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
```

Reabra o terminal/ambiente do agente depois de instalar as ferramentas e siga o build oficial em https://github.com/ggml-org/whisper.cpp. Clone a tag `v1.9.6` numa pasta permanente, execute `cmake -S <pasta> -B <pasta>/build -DGGML_CUDA=OFF` e `cmake --build <pasta>/build --config Release --parallel`. O executável costuma ficar em `build/bin/Release/whisper-cli.exe`. Preserve também as DLLs ao lado dele; configure `whisper.executavel` com o caminho completo. Se a instalação pedir reinício, não continue como se já estivesse concluída.

Para wacli x64, exemplo de download fixado e com hash oficial conferido:

```powershell
$zip = Join-Path $env:TEMP 'wacli-0.26.1.zip'
Invoke-WebRequest 'https://github.com/openclaw/wacli/releases/download/v0.26.1/wacli_0.26.1_windows_amd64.zip' -OutFile $zip
if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne '7b7f760db4ab6f25233e24316348fa6ddaeea9122e6fdf4335ba779f710a981e') { throw 'SHA-256 do wacli não confere' }
Expand-Archive $zip -DestinationPath (Join-Path $env:LOCALAPPDATA 'whatsapp-local/wacli')
```

Não sobrescreva uma instalação existente sem conferir. Adicione a pasta do wacli.exe e do ffmpeg/ffprobe ao PATH **do usuário**, com autorização, e reabra o terminal. Alternativamente, configure `executavel` na conta wacli e em `whisper` com os caminhos absolutos. Confirme que ffmpeg/ffprobe também são encontrados numa tarefa agendada. Windows ARM não tem binário nativo do wacli nessa release: pare e explique, em vez de prometer suporte não validado. Se winget não existir, use os instaladores dos fornecedores com participação do usuário.

## 3. Clonar e configurar

```sh
git clone https://github.com/lgarciasbr/whatsapp-local.git
cd whatsapp-local
python3 instalar.py
```

No Windows use `py -3.13 instalar.py` (ou o Python nativo instalado). O instalador cria `wa.cmd` sem exigir symlink/admin. Até ajustar o PATH, use `python <caminho-do-clone>/wa ...` para os comandos. O agendamento usa caminhos absolutos, não depende de encontrar o comando wa no PATH.

Escolha a fonte:
- **wacli (recomendado sem servidor):** crie uma conta nomeada com `wacli accounts add NOME` e indique esse mesmo nome em `conta_wacli`. O usuário conclui o QR/código no celular. Uma conta por número, sem desfazer sessões existentes.
- **WAHA:** URL/sessão/chave de um servidor que o usuário já tem. A chave deve ser digitada no terminal, nunca colada no chat nem salva no Git. Não instala um servidor WAHA automaticamente.
- **Desktop:** somente o aplicativo nativo do Mac. Não tente ler o banco do app de Windows.

Se o instalador parar na conferência por falta de pareamento, termine esse passo e rode-o novamente preservando o config. Não refaça contas/sessões às cegas.

## 4. Modelo local

Primeiro `wa modelo`. Se não encontrar modelo existente, explique custo de disco/download e peça consentimento. Exemplo mais leve:

```sh
wa baixar-modelo turbo-leve
wa baixar-modelo turbo-leve --confirmado
```

O comando confere tamanho/SHA-256. Não baixe modelos sem autorização. Não use API de transcrição como atalho.

## 5. Ativar coleta nativa (padrão sugerido: 30 minutos)

Depois de `wa diagnostico --conectar` passar e com autorização do usuário:

```sh
wa agendar --tarefa coletar --minutos 30 --instalar
wa agendar --tarefa coletar --status
```

O instalador também oferece essa etapa, mas não ativa sem o sim. macOS usa launchd; Linux usa systemd de usuário ou cron; Windows usa Agendador de Tarefas, com usuário conectado, sem gravar senha. Não precisa manter terminal/IA aberto. O computador precisa estar acordado; o agendamento não promete acordá-lo de sono profundo. No Windows, a sessão do usuário precisa estar aberta; no Linux, o timer depende da sessão/serviço de usuário. Não ative dois agendadores para a mesma tarefa (ex.: nativo e Orca simultaneamente).

Antes de depender da próxima rodada, teste o executor exato do agendamento:

```sh
python3 scripts/rodar_agendado.py --config <config.json-do-usuario> --tarefa coletar
wa diagnostico --conectar --agendamento coletar
```

Depois aguarde uma **rodada nativa real**, confira o horário em `<dados>/logs/coletar-resultado.json` e volte ao diagnóstico. Registro da tarefa não é prova de execução. Logs são privados em `<dados>/logs/`; `codigo=0` confirma uma execução boa, `codigo=null` indica execução incompleta/em andamento. Não reporte sucesso se o agendador disser acesso negado ou se não houver resultado recente.

Para remover: `wa agendar --tarefa coletar --remover`. Para usuários que também quiserem exportação automática, configure `sync.conversas` e use separadamente `wa agendar --tarefa sync --minutos 30 --instalar`. A coleta não escolhe conversas nem gera transcripts.

## 6. Pedido de transcript pela IA

Exemplo: “Gera o transcript com Maria dos últimos 30 dias e salva em Documentos/Conversas.”

1. Confirme conta, conversa e período; não chute se houver nomes ambíguos. Escolha a pasta com o usuário.
2. Use `wa inventario --com ... --dias 30`; respeite as permissões de download da fonte Desktop.
3. Use `wa transcrever --com ... --dias 30` para incorporar áudio/vídeo localmente.
4. Use `wa exportar --com ... --dias 30 --destino <pasta>`.
5. Confira que foram gravados `Mensagens.json`, Transcript Markdown e os anexos disponíveis. Informe mídia pendente/erro sem declarar que expirou sem evidência. A exportação preserva o histórico que já existe.

Instale a skill `whatsapp-local` no agente e recarregue seus recursos para descobrir os comandos. No Windows o instalador copia o arquivo da skill, então reinstale/atualize essa cópia quando atualizar o clone.

## Critério de instalação entregue

Só diga “pronto” quando dependências e modelo passarem, a conta estiver conectada, a coleta tiver código 0, uma rodada do agendador nativo tiver sido observada e um transcript de teste escolhido pelo usuário tiver sido gerado. Se faltar participação do usuário, permissão do sistema ou uma plataforma de teste, liste o que ficou pendente.

Para relatar falhas, envie sistema/arquitetura, versões, comando, mensagem de erro e saída de `wa diagnostico --json`. Remova nomes, números, chaves, caminhos privados e conteúdo das conversas antes de compartilhar. A ferramenta não envia mensagens. Se o usuário pedir análise à IA, o texto acessado pelo agente pode ir ao provedor desse agente, conforme sua configuração.
