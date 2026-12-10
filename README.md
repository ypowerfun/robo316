# Pedido Automático 316

Aplicativo Python para Windows 10 e 11 x64. O painel acompanha a rotina **316 – Digitar Pedido de Venda** na mesma sessão de trabalho.

## Executar a partir do GitHub

Com Python 3.12 x64, crie o ambiente e instale as dependências na pasta do projeto.

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Instale o Tesseract OCR para Windows com o idioma `eng`. Crie a pasta `dados` e copie sua base de filiais para o caminho definido em `base_clientes` no `config.json`. Abra `Iniciar.cmd`. O acesso ao WinThor continua pelo atalho habitual. Quem usa o atalho opcional da VM pode definir `servidor_graphon` no mesmo arquivo com o hostname da sua instalação.

Os testes usam a base e os pedidos fictícios em `tests/fixtures` e podem ser executados com `.venv\Scripts\python.exe -m unittest discover -s tests -v`.

## Atualização da instalação portátil

Feche o painel e extraia o ZIP de atualização na pasta que contém `Pedido Automatico 316.exe`, substituindo os módulos existentes. O ZIP de atualização reúne o painel, o executor e suas dependências Python na mesma revisão. A base local, o histórico e a calibração ficam na instalação.

Para preparar uma atualização a partir de um clone sincronizado com o GitHub, use o commit que passou nos testes. O Git lê diretamente os arquivos desse commit.

```bat
git archive --format=zip -o Atualizacao-316.zip HEAD -- ":(top,glob)*.py" windows/iniciar.pyw
```

## Instalador para outros computadores

Na pasta do aplicativo que já funciona, compile `instalador/Pedido316.iss` com o Inno Setup 6 (instruções em `instalador/LEIA-ME.txt`). O instalador leva o aplicativo, o ícone, os atalhos e, se existirem na pasta, `runtime` e `dados`. Ao final da instalação, `instalador/verificar-instalacao.ps1` confere Python 3.12 com tkinter, as bibliotecas e o Tesseract OCR e baixa somente o que faltar. O mesmo verificador está no menu Iniciar ("Verificar instalação…"), em `Verificar instalacao.cmd` e é oferecido pelo lançador quando o runtime ou uma biblioteca não é encontrado.

Para **Windows 7 SP1 x64** há um instalador separado, em `instalador/win7` (o do Windows 10/11 continua o mesmo). No computador com Windows 10/11, `instalador/win7/preparar-win7.ps1` prepara o Python 3.8.10 com bibliotecas compatíveis, o Tesseract OCR e o Visual C++. Em seguida, `instalador/win7/Pedido316-Win7.iss` gera um instalador que roda no Windows 7 sem internet e sem PowerShell. O passo a passo está em `instalador/win7/LEIA-ME-WIN7.txt`.

O lançador `Pedido Automatico 316.exe` é compilado de `windows/launcher.c` com o ícone `windows/robo.ico` (16 a 256 px):

```bash
x86_64-w64-mingw32-windres -c 65001 windows/launcher.rc -O coff -o launcher.res
x86_64-w64-mingw32-gcc -municode -mwindows -O2 -s windows/launcher.c launcher.res -o "Pedido Automatico 316.exe" -lshell32
```

## Abrir e fazer um pedido

1. Para a distribuição portátil, extraia **todo** o ZIP em uma pasta onde seu usuário possa gravar arquivos. Abra **Pedido Automatico 316.exe**. Para ter um ícone na área de trabalho, crie um atalho para esse executável.
2. A tela inicial procura o WinThor e lista as rotinas com janela aberta. Com o WinThor aberto em outra rotina, ela solicita a abertura da 316. Quando a 316 aparece, o aplicativo fixa o painel a seu lado. Para iniciar o lote, deixe a 316 na tela **Selecionar Cliente**.
3. Clique em **Adicionar arquivos…**. Escolha um ou mais PDFs, CSVs ou XLSXs. Para acrescentar arquivos de outra pasta, clique novamente em **Adicionar arquivos…**. Confira os itens e a sequência numerada na fila antes de iniciar.
4. Clique em **Configurar filiais por pedido…**. Cada linha identifica o arquivo e o pedido. A filial que recebe vem preenchida com a filial do documento. Ao alterá-la, confira na mesma linha o cliente encontrado na base.
5. Preencha a **Saída / NF** de cada pedido e clique em **Salvar**. Por exemplo, uma saída **36** preenche Filial e Filial NF com **36** naquele pedido. A fila conserva as filiais configuradas ao acrescentar outros arquivos.
6. Clique em **Iniciar pedido (usa mouse e teclado)**. O resultado mostra os números confirmados durante o lote, os já criados e eventuais gravações a conferir. Para interromper, use **Parar**, **Esc** ou **Ctrl+Shift+Q**. A parada encerra o envio de novos comandos e preserva o estado em que o WinThor ficou.

## Acesso pela TOTVS Cloud (GraphOn)

Abra o **AppController** pelo atalho habitual e faça o login normalmente. Após abrir WinThor no catálogo, abra **316 – Digitar Pedido de Venda** e deixe a tela **Selecionar Cliente** visível. O painel mostra **AppController detectado** enquanto espera e **GraphOn · Rotinas: 316** quando identifica o formulário. O robô usa a sessão Windows em que foi aberto.

Ao iniciar o lote, o executor confere o processo e a janela de seleção que o painel acompanhava no momento do clique. Janelas da 316 abertas em paralelo podem permanecer abertas.

A detecção consulta o processo AppController e seus auxiliares, os títulos das janelas publicadas e, quando o formulário vem desenhado dentro da sessão, a barra de título e a identificação do WinThor por OCR. O perfil visual usa a escala e os tamanhos configurados para a 316. Mantenha o cabeçalho e as caixas de confirmação visíveis durante o lote. **Detalhes da conexão** na tela de espera mostra os processos e títulos de janelas do GraphOn encontrados nesta estação.

Em máquinas virtuais (VirtualBox, por exemplo), o robô e o OCR rodam com prioridade abaixo do normal e cada leitura do Tesseract usa um único núcleo, para não tirar o processador do AppController. Se o Windows marcar o WinThor como sem resposta, o robô não envia teclas nem cliques até ele voltar e registra **WinThor sem resposta** no log. Reserve ao menos 2 processadores e 4 GB de memória para a VM. O log de cada lote registra núcleos e memória da máquina.

A conexão, o título publicado e o reconhecimento de um formulário dentro do menu foram exercitados com simulações locais. Confira o primeiro pedido na sessão real da sua empresa.

## Como o robô interpreta seus arquivos

| Entrada fornecida | Cliente da 316 | Produtos e quantidades | Segunda linha de Obs. |
| --- | --- | --- | --- |
| pedido.pdf | Filial 58 → 90001 | 100101 × 1, 100102 × 1, 100103 × 1 | PEDIDO PARA ATENDER CLIENTE: 600001 ALFA |
| itens.csv | Filial 58 → 90001 | 200101 × 1, 200102 × 1, 200103 × 1, 200104 × 1 | Fica sem preenchimento |

**Base de clientes.** Coloque sua base local em `dados/CNPJ FILIAIS RC.xlsx`. A aba ativa contém **Cliente** na coluna A e **Código** da filial na coluna B, incluindo códigos alfanuméricos como **1A**. Para atualizar o cadastro, substitua a base mantendo esse formato e reabra o aplicativo.

**Planilhas.** Em CSV e Excel comuns, o que vale é a posição: a coluna **A** é a filial, a **B** o código do produto e a **C** a quantidade, seja qual for o texto do cabeçalho (`FILIAL;PRODUT;QTD`, `Loja;Código;Qtde`...). A primeira linha é tratada como cabeçalho, a menos que já traga filial, produto e quantidade; nesse caso a planilha não tem cabeçalho e essa linha vira item. As colunas opcionais `PEDIDO` e `ATALHO` são reconhecidas pelo nome a partir da coluna D, e as demais colunas são ignoradas. A planilha de distribuição (`FL SAIDA`, `COD` e as filiais de destino a partir da coluna C) continua com a leitura própria. Um mesmo arquivo pode conter várias filiais. As linhas da mesma filial formam um pedido e mantêm a ordem de origem, inclusive quando intercaladas. Use a coluna opcional `PEDIDO` para distinguir dois pedidos da mesma filial no mesmo arquivo. `ATALHO` pode conter F1 a F12 ou Enter. O padrão é F10. Em `QTD` escrita como texto, use vírgula para decimais (**1,5**) e escreva mil como **1000** ou **1.000,00**. Um valor como **1.000** é recusado na prévia por ser ambíguo. No XLSX, o leitor percorre as abas visíveis no mesmo formato. O fluxo das planilhas pula a aba Total.

**Distribuição por filial.** Em um XLSX ou CSV com `FL SAIDA` na coluna A e `COD` na B, informe os códigos das filiais que recebem na primeira linha, a partir de C. Cada quantidade positiva inclui o produto da linha no pedido da respectiva coluna. Células vazias e zeros são ignorados. A fila segue as colunas da esquerda para a direita e os produtos de cima para baixo. Se houver mais de uma saída para o mesmo destino, cada saída gera um pedido próprio. O painel já traz o cliente do destino e a saída da coluna A para Filial e Filial NF. O importador entrega cada pedido à mesma rotina de lançamento usada na versão `a533dbb2` para PDF e CSV.

**PDF.** O perfil lê o relatório **PEDIDO DE VENDA** fornecido, identifica FILIAL, CLIENTE, PEDIDO e a coluna QT.(UN.), e confere a soma das quantidades com o TOTAL do relatório. Cada sequência completa de páginas corresponde a um pedido. O OCR entra automaticamente nas páginas em imagem. A prévia indica o método usado. Os textos do rodapé aparecem para consulta. A segunda linha de Obs. recebe o código e o primeiro nome após o prefixo configurado.

## O que acontece na rotina

O robô preenche o cliente, pressiona Enter, confere o cadastro carregado e inicia o pedido com F10 ou o atalho informado. Confere o destinatário no cabeçalho e preenche a filial de saída, a filial NF e o tipo de venda **10**. Seleciona o círculo **Terceiro** e aciona em seguida o campo de código da **Transportadora**. Se o aviso demorar, o robô relê o frete. Com Terceiro ainda desmarcado, tenta uma vez pelo rótulo e volta ao campo de código. Quando a 316 pergunta se deseja alterar o tipo de entrega, confirma **Sim**, informa **5576** e aguarda o código e o nome da transportadora carregarem antes de abrir Itens. Na janela publicada pelo GraphOn, o leitor também confere a pergunta do frete e lê o rótulo Sim dentro da moldura do botão.

Na aba Itens, informa o código e a quantidade de cada linha e clica na seta verde uma vez. Se aparecer **“Estoque Insuficiente! … Deseja Incluí-lo assim mesmo?”**, clica em **Sim**, registra o aviso e aguarda o aumento do contador da grade. Se o contador atrasar ou ficar ilegível, o robô procura a sequência, o código e a quantidade na mesma linha visível da grade, inclusive quando a grade está ordenada por produto. O log registra a leitura do contador e como a inclusão foi confirmada. Se outra janela ganhar foco durante essa espera, o robô aguarda o retorno à aba Itens do mesmo número de pedido antes de retomar a conferência.

Para PDF, preenche a segunda linha de Obs. em Total. Grava com F2, confirma **Sim** e clica em **Continuar** quando aparece a janela de bloqueios do pedido. O número do recibo final deve coincidir com o número do cabeçalho. O robô registra o número confirmado, fecha o recibo com **OK** e usa **F9** se o mesmo pedido continuar aberto. Ele aguarda a seleção de cliente antes de iniciar o próximo pedido e encerra o lote após o último.

Em **Pedidos criados…**, o painel exibe a filial que recebe, o cliente da 316 e o número completo de cada pedido confirmado, inclusive após fechar e reabrir o aplicativo. Para pedidos de versões anteriores, o painel recupera os dados disponíveis nos logs locais.

Antes do F5, o robô aguarda duas leituras estáveis do número do pedido e registra cada mudança de leitura no log. No cabeçalho, o robô compara o código com o destinatário do lote. Se o código estiver encoberto ou ilegível, a leitura do CNPJ exclusivo da base pode confirmar a filial. Um código numérico divergente bloqueia o avanço. As abas Itens e Total só recebem entradas depois da confirmação dos dados do cabeçalho. O log indica cada campo de filial, o frete, a transportadora e os atalhos enviados.

No GraphOn, o log registra o cliente carregado, o envio do F10 e a janela de venda confirmada. O robô acompanha a nova janela mesmo quando um auxiliar da mesma conexão a publica. Se o painel receber o foco nessa transição, o robô procura a janela vinculada. Se você mudar para outro aplicativo, volte à 316 para a espera prosseguir. Ao final, o log registra o F9 quando usado e a volta à seleção de cliente.

Durante uma consulta, o painel mostra a etapa que está aguardando. Na seleção, depois de Enter, o robô lê código, nome, endereço e CNPJ. Duas leituras confirmam o destinatário quando o código confere e o nome ou o endereço foi carregado. Um CNPJ exclusivo da base também permite reconhecer a filial quando o cadastro já estava na tela ou o código ficou ilegível. Código numérico divergente ou CNPJ legível diferente do esperado bloqueia o F10. Se a espera terminar, o resultado indica o código lido e quais campos apareceram. Para cada produto, a descrição ainda precisa estabilizar. Depois da seta verde, espera o contador da grade confirmar a inclusão. Durante a gravação, aguarda os botões e o número do recibo. A espera repete apenas as leituras da tela. Esc, Ctrl+Shift+Q e o botão Parar continuam disponíveis.

Enquanto o WinThor exibir um aviso reconhecido de carregamento, como “Aguarde” ou “Processando”, a espera continua. Se a tela permanecer inconclusiva por 120 segundos sem esse aviso, o robô registra a etapa e interrompe o lote. O limite pode ser ajustado pela chave opcional `tempo_carregamento` em `config.json`, em segundos. O valor 0 permite esperar até a confirmação ou a parada manual. O OCR aceita uma vírgula de leitura após códigos inteiros, como `90001,`, e confere todos os dígitos.

## Ajustar à instalação do WinThor

O perfil inicial foi montado pelos prints da rotina PCSIS316 versão 38.0.09.150. **A primeira execução precisa ser conferida na sua estação.** Os exemplos de entrada foram testados. O executável abriu no Wine com as bibliotecas Windows incluídas. A listagem e a fixação do painel foram exercitadas com janelas Win32 de teste das rotinas 238 e 316. Os passos da venda foram testados em simulação. O texto exato do último recibo e a posição dos campos da sua instalação ainda precisam de validação no WinThor.

O painel ocupa 320 pixels ao lado da 316 quando há espaço. Durante o lote a rotina pode ficar à frente do painel, deixando os campos visíveis para leitura. O painel acompanha a movimentação da janela, pode restaurá-la se estiver maximizada e reposicioná-la horizontalmente. A leitura e os cliques usam regiões relativas à janela.

Em outro computador não é preciso calibrar. Ao clicar em **Iniciar pedido**, o robô mede a janela da 316 e confere a escala de exibição do Windows (125%, 150%...). Com a janela maior que o perfil, as regiões de leitura e clique, as caixas de confirmação, o recibo, o botão Terceiro e a grade de itens são ajustados na mesma proporção, e cada código digitado (cliente, filial, produto, quantidade) é confirmado pelo próprio valor esperado. O log registra o evento **escala da janela** com o tamanho medido e a ampliação.

Quando o Windows amplia o AppController, o robô também o configura (somente para o usuário atual) para mostrar a 316 em 100%, igual ao computador calibrado, e avisa no painel: feche e abra o AppController uma vez depois do lote. O instalador faz o mesmo ajuste quando os monitores não estão em 100%. Para desfazer, em Propriedades do AppController.exe > Compatibilidade > Alterar configurações de DPI alto, desmarque "Substituir o comportamento de escala de DPI alta".

A calibração manual só é pedida se a janela mudar de proporção (outro tema ou outra versão do WinThor).

Para calibrar, clique em **Calibrar telas…** no painel, abra `Calibrar 316.cmd` na pasta do aplicativo ou use o atalho **Calibrar telas da 316** no menu Iniciar. O console guia as quatro telas na ordem (seleção, cabeçalho, itens e total): ele mostra o tamanho de cada janela aberta, avisa as telas que o ajuste automático já cobre e permite pular qualquer uma. O console sempre usa o Python do aplicativo, mesmo que `calibrar.py` seja aberto com outro Python do computador. Para calibrar uma tela específica:

```bat
runtime\python.exe calibrar.py selecao
runtime\python.exe calibrar.py cabecalho
runtime\python.exe calibrar.py itens
runtime\python.exe calibrar.py total
```

Faça uma tela por vez. O terminal informa o campo a ser apontado. Use F8 para capturar cada um dos dois cantos internos do campo. Para **terceiro**, enquadre apenas o círculo do botão de opção. Para **obs2**, enquadre a segunda caixa de observação. Esc descarta a calibração em andamento. Para corrigir um único campo no mesmo tamanho de janela, use, por exemplo, `runtime\python.exe calibrar.py total obs2`. O perfil fica em `workflow_316.json`, junto com os títulos, atalhos, mensagens esperadas e regras de reconhecimento do recibo. Os tempos, a base e o modelo de observação ficam em `config.json`.

## Interrupções e histórico

A pasta `execucoes` contém um log JSONL por lote, a imagem da janela em caso de erro após a conexão e o histórico local em SQLite. O log registra o arquivo, o cliente, a filial de saída, o produto, a quantidade e a linha de origem. Um aviso inesperado ou uma perda de foco interrompe o lote. Antes de reiniciar, confira o pedido que ficou aberto e retorne à tela de seleção de cliente.

A tentativa de gravação é registrada antes de F2. Se o recibo não puder ser confirmado, o número do cabeçalho aparece como **a conferir**. Consulte esse número no WinThor. Depois de conferir, clique em **Conferir pedidos pendentes…** no painel, selecione o número e escolha **Foi gravado** ou **Não foi gravado**. O painel pede confirmação antes de alterar o histórico. O mesmo pode ser feito no terminal, executando **apenas o comando correspondente ao resultado**.

```bat
runtime\python.exe conferir.py NUMERO criado
runtime\python.exe conferir.py NUMERO nao-gravado
```

O primeiro registra a confirmação no histórico. O segundo libera aquela origem para uma nova tentativa. Esses comandos atuam no histórico local. Pedidos de origem numerados são reconhecidos por filial e número. Em planilhas sem número, o histórico considera também o caminho do arquivo e a lista de itens. Mover ou renomear essas planilhas muda sua identificação.

## Código e teste sem lançar vendas

`app.py` contém o painel, `dock.py` identifica as rotinas e posiciona o painel, `input_reader.py` normaliza os pedidos, `detector.py` acessa as janelas da 316 e `runner.py` executa o lote. Para exibir a prévia em JSON ou rodar os testes com o Python incluído, use os comandos abaixo.

```bat
runtime\python.exe input_reader.py "C:\Pedidos\pedido.pdf"
runtime\python.exe -m unittest discover -s tests -v
```

Para executar o código-fonte com um Python 3.12 próprio, crie um ambiente virtual com `py -3.12 -m venv .venv`, instale `.venv\Scripts\python.exe -m pip install -r requirements.txt` e abra `Iniciar.cmd`. Na distribuição de código sem a pasta runtime, o OCR usa o Tesseract instalado no Windows com o idioma definido em `config.json`. O pacote portátil já contém o modelo de inglês usado na verificação do pedido de exemplo.

### Verificação de controles em segundo plano

Com o cabeçalho do pedido aberto, use **Verificar controles em segundo plano**. O painel consulta os controles que o GraphOn expõe ao Windows e salva o relatório em `execucoes/Controles-316-*.json`. Esse botão executa somente a leitura.

O botão **Iniciar pedido (usa mouse e teclado)** executa o fluxo visual na sessão atual e precisa do foco da 316 durante o lote.
