# Hardware Monitor Overlay

Barra de monitoramento de hardware que fica sempre visivel no topo da tela, com o
layout do projeto **Hardware Overlay** (Claude Design) reproduzido em widgets nativos
(PySide6 / Qt 6).

## O que ele faz

- Barra fixa no topo, **acima de qualquer janela** — continua visivel enquanto o
  programa estiver rodando, sem depender do aplicativo em primeiro plano.
- **Vidro de verdade**: usa o acrilico do Windows (`SetWindowCompositionAttribute`),
  entao o fundo atras da barra fica desfocado, nao apenas coberto por uma cor. A
  janela tem exatamente o tamanho da barra e um recorte arredondado — nao existe
  moldura invisivel roubando cliques em volta.
- **Botao de recolher/expandir a direita.** Os dois botoes sao quadrados e ficam
  centralizados na vertical; a altura da barra e ditada pelas colunas quando
  expandida e encolhe ate a altura dos botoes quando recolhida.
- **Cada componente selecionado expande a barra para a esquerda**: a borda direita
  fica ancorada, entao a barra cresce no sentido contrario.
- **Mover exige segurar 2 segundos.** Pressione a barra e aguarde: uma linha na cor
  de destaque preenche a base, a borda acende e so entao o arrasto e liberado. Ao
  soltar o botao do mouse a posicao trava de novo (e fica salva).
- **Bloqueio do mouse pela bandeja.** O icone `hm` indica o modo atual:
  - **quadrado preenchido** = o mouse interage com a barra;
  - **quadrado vazado** = o mouse atravessa a barra e clica no que estiver atras.
  Um clique simples no icone alterna; um clique duplo mostra/esconde a barra.
- Menu de componentes no botao `+`, com tema claro/escuro, igual ao layout original.

## Requisitos

- Windows 10 versao 1803+ / Windows 11 (o acrilico depende disso; sem ele a barra
  cai para um vidro fosco sem desfoque)
- Python 3.10+ apenas para rodar a partir do codigo ou para gerar o executavel

## Executavel

```powershell
.\build.ps1
```

Gera `dist\HardwareMonitor\HardwareMonitor.exe` (pasta com as DLLs ao lado). Para um
arquivo unico:

```powershell
.\build.ps1 -OneFile
```

A pasta e o padrao de proposito: o modo arquivo unico se autoextrai em `%TEMP%` a
cada abertura — padrao que antivirus olham torto e que atrasa a inicializacao junto
com o Windows.

Para iniciar junto com o sistema, marque **Iniciar com o Windows** no menu da bandeja —
isso grava o caminho do executavel em
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. Desmarcar remove o registro.

## Rodar a partir do codigo

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pythonw main.py
```

## Menu da bandeja

| Item | O que faz |
|---|---|
| Mouse interage com a barra | Liga/desliga o click-through (`WS_EX_TRANSPARENT`) |
| Mostrar a barra | Esconde sem fechar o programa |
| Expandida | Mesmo efeito do botao de recolher |
| Componentes | As 10 metricas, iguais as do menu `+` |
| Aparencia → Tema / Cor de destaque | Claro/escuro e 4 acentos |
| Aparencia → Mostrar medidores | Liga/desliga as barrinhas |
| Aparencia → Vidro com desfoque | Liga/desliga o acrilico |
| Aparencia → Tamanho | 90–150% |
| Aparencia → Opacidade do vidro | Barra deslizante de 20% a 80% (quanto o vidro e tingido; o desfoque continua aparecendo mesmo no maximo) |
| Atualizacao | Intervalo de leitura: 500 ms a 3 s |
| Iniciar com o Windows | Registro `Run` do usuario atual |
| Reposicionar no topo | Volta para o canto superior direito |

## Metricas e de onde vem cada leitura

| Sigla | Fonte | Precisa de algo? |
|---|---|---|
| CPU, RAM, REDE | psutil (APIs do proprio Windows) | nao |
| DISCO | contador PDH `\PhysicalDisk\% Disk Time` — uma barra por disco fisico, com a letra da unidade (`C:`, `F:`) a esquerda quando ha mais de um | nao |
| GPU, GPU T, VRAM, WATTS (GPU) | `nvidia-smi` em modo loop | driver NVIDIA |
| CPU T e WATTS (CPU) | MSI Afterburner, HWiNFO (memoria compartilhada) ou LibreHardwareMonitor/OpenHardwareMonitor (WMI) | **sim, veja abaixo** |
| FPS | memoria compartilhada do RivaTuner (RTSS) | **sim, RTSS/Afterburner + jogo aberto** |

Cada fonte so e ligada quando a metrica correspondente esta selecionada. Se voce nao
marcar FPS, o programa nem abre a memoria do RTSS; se nao marcar nada de GPU, o
`nvidia-smi` nao e executado.

### Por que a temperatura e o consumo da CPU aparecem como `--`

Nao existe API no Windows, em modo usuario, que devolva a temperatura ou a potencia
do pacote da CPU. Esses valores moram em registradores do processador (MSR / SB-TSI)
que so podem ser lidos em modo kernel. Todo programa que mostra isso — HWiNFO,
LibreHardwareMonitor, Core Temp, Ryzen Master — **instala um driver em ring 0** para
conseguir o acesso.

O que foi testado nesta maquina:

- `Win32_PerfFormattedData_Counters_ThermalZoneInformation` / contador
  `\Thermal Zone Information(*)\Temperature`: existe (`\_TZ.TZ00`, `\_TZ.TZ10`), mas
  devolve **valor fixo** — 27,9 °C parados mesmo com a CPU a 75% de carga. E uma
  zona ACPI decorativa desta placa-mae, nao serve; por isso nao e usada (mostrar um
  numero errado seria pior que mostrar `--`).
- `MSAcpi_ThermalZoneTemperature` (root\WMI): nao existe nesta maquina.
- Namespaces `root\LibreHardwareMonitor` e `root\OpenHardwareMonitor`: nao existem
  porque nenhum dos dois esta instalado.

**Este programa nao instala driver nenhum** — por decisao de projeto, veja a secao de
anti-cheat. Ele apenas *le* quem ja tiver o driver:

- **MSI Afterburner** — basta estar aberto. Ele publica `CPU temperature` e
  `CPU power` na memoria compartilhada `MAHMSharedMemory` e a barra le de la. E a
  fonte mais provavel de ja estar rodando em maquina de jogo.
- **HWiNFO** — em Settings, ligue *Shared Memory Support*. Deixe o HWiNFO aberto
  (pode ser so a janela de sensores) e a barra passa a mostrar `CPU T` e somar o
  consumo do pacote da CPU aos watts da GPU.
- **LibreHardwareMonitor** — abra e deixe rodando; ele publica no WMI e a barra le de
  la. Vale tambem para GPUs AMD/Intel.

O menu da bandeja mostra qual fonte esta ativa (`GPU: nvidia-smi | Temp: HWiNFO | FPS: --`)
e o menu `+` marca com `n/d` o que nao esta disponivel no momento.

## Uso junto com jogos e anti-cheat (BattlEye, EAC, Javelin/BF6)

O que este programa faz, item por item — todas as chamadas nativas usadas estao em
`hwoverlay/native.py` e `hwoverlay/sensors.py`, sao poucas e da para conferir:

| Tecnica | Usa? |
|---|---|
| Injecao de DLL em outro processo | **nao** |
| Hooks (`SetWindowsHookEx`, hooks de DirectX/Vulkan/OpenGL) | **nao** |
| `OpenProcess` / `ReadProcessMemory` / `WriteProcessMemory` / `CreateRemoteThread` | **nao** |
| Driver em ring 0 / `DeviceIoControl` em driver proprio | **nao** |
| Leitura de teclado ou mouse global (`GetAsyncKeyState`, `SendInput`) | **nao** |
| Janela propria sempre no topo (`WS_EX_TOPMOST`, `WS_EX_LAYERED`, `WS_EX_TRANSPARENT`) | sim |
| Contadores de performance do Windows (PDH) e psutil | sim |
| `nvidia-smi` como processo filho | sim |
| Leitura **somente leitura** de memoria compartilhada publicada por RTSS/HWiNFO | sim, e so quando a metrica esta marcada |
| Consulta WMI ao LibreHardwareMonitor | sim, e so quando a metrica esta marcada |

Ou seja: para o anti-cheat, este programa e uma janela comum que desenha a si mesma,
como o relogio da barra de tarefas. Ele nunca toca no processo do jogo.

Pontos de atencao que **nao dependem deste programa**:

1. **RTSS / MSI Afterburner injetam** no jogo para desenhar o OSD deles — e esse o
   componente que os anti-cheats historicamente implicam, nao a nossa leitura. Se voce
   nao usa RTSS hoje, nao marque FPS e nada muda.
2. **HWiNFO / LibreHardwareMonitor carregam driver em ring 0** (familia WinRing0).
   Esses drivers estao na lista de drivers vulneraveis da Microsoft e sao exatamente o
   tipo de coisa que BattlEye e anti-cheats de kernel reclamam. **Recomendacao: nao
   deixe esses programas abertos durante partidas em jogos com anti-cheat de kernel.**
   Nessas sessoes `CPU T` e o consumo da CPU vao aparecer como `--` — e o preco de
   nao instalar driver nenhum.
3. **Jogos em tela cheia exclusiva** ignoram qualquer overlay que nao use hook de
   DirectX/Vulkan. Use *janela sem bordas* (borderless) — nele a barra aparece
   normalmente. A cada 4 s o programa reforca o `HWND_TOPMOST`.
4. O executavel gerado **nao e assinado**. Se o antivirus ou o anti-cheat reclamar do
   binario em si, use a build em pasta (padrao) e adicione a pasta a lista de
   excecoes — o modo arquivo unico se extrai em `%TEMP%`, o que gera mais alarme falso.

## Configuracao

Salva automaticamente em `%APPDATA%\HardwareOverlay\config.json` (posicao, componentes,
tema, escala, opacidade, desfoque, intervalo, estado do click-through). Apagar o
arquivo restaura os padroes.

## Limitacoes conhecidas

- Sem acrilico (Windows anterior ao 1803, ou opcao desligada) a barra vira um vidro
  fosco opaco, sem desfoque do fundo.
- Enquanto a barra e arrastada o acrilico e trocado por um desfoque mais simples: o
  acrilico do Windows engasga em janelas que se movem.
- As fontes do layout sao IBM Plex Sans/Mono; se nao estiverem instaladas, o programa
  cai para Segoe UI / Cascadia Mono. Instalar o IBM Plex deixa identico ao design.

## Estrutura

```
main.py                 ponto de entrada
hwoverlay/
  app.py                controlador: liga config, sensores, barra, menu e bandeja
  overlay.py            janela da barra (ancoragem a direita, arrasto por pressao)
  menu.py               popup de selecao de componentes
  widgets.py            GlassWindow + colunas, botoes, checkbox e pilulas
  theme.py              tokens de cor/tipografia vindos do layout
  sensors.py            psutil, PDH, nvidia-smi, WMI, HWiNFO e RTSS
  tray.py               icone `hm` e menu da bandeja
  native.py             acrilico, recorte arredondado, click-through, topmost
  config.py             persistencia em %APPDATA%
  startup.py            chave Run do Windows
tools/make_icon.py      gera assets/hm.png e assets/hm.ico
HardwareMonitor.spec    receita do PyInstaller
build.ps1               script de build
```
# personalHWMonitor
