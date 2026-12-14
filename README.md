# Email

Programa de desktop (Python + PySide6) para ler e enviar e-mail das contas Gmail, mais simples que o Outlook.
Roda em Windows e Linux. Feito pela RODSOFT.

Downloads prontos: https://rodsoft.com.br/downloads.php e https://github.com/nihause/email/releases

## Instalar

**Windows:** baixe `Email-<versão>-Setup.exe`, abra e clique em Avançar, Avançar, Concluir. Instala só para o seu usuário
(não pede senha de administrador), cria o atalho no menu Iniciar e, se quiser, na área de trabalho, e aparece em
Configurações, Aplicativos para desinstalar. Não precisa de Python.
Se o Windows avisar sobre programa desconhecido, clique em Mais informações e depois em Executar assim mesmo (o instalador ainda não é assinado).
Também há a versão portátil, `Email-<versão>-Windows.zip`: extraia numa pasta sua e abra `Email.exe`.

**Linux:** baixe `Email-<versão>-Linux.tar.gz`, extraia e rode o instalador:

```
tar -xzf Email-1.0.0-Linux.tar.gz
cd email-1.0.0
./instalar.sh
```

O instalador cria um ambiente isolado (`.venv`), instala o PySide6 e cria o atalho "Email" no menu de aplicativos.
Precisa de `python3` e `python3-venv`. Se faltar biblioteca gráfica: `sudo apt install libnss3 libxkbcommon-x11-0 libxcb-cursor0`.

**Pelo código-fonte (qualquer sistema):**

```
pip install -r requirements.txt
python main.py
```

## Formalizar com a CIA

Na janela de nova mensagem, o botão **Formalizar com a CIA** reescreve o texto em linguagem formal usando a CIA, a IA local do escritório (`/cia/api/v1/chat.php`). Se houver trecho selecionado, só ele é trocado; senão, o texto todo. Ctrl+Z desfaz. Na primeira vez o programa pede a chave da API da CIA e a guarda neste computador (chaveiro do sistema, se o pacote `keyring` existir). O texto vai para o servidor da CIA, do próprio escritório; nada vai para serviço de terceiros. Endereço padrão: `https://rodrigonchagas.adv.br/cia`.

## Atualização

O programa procura versão nova sozinho ao abrir (no máximo a cada 12 horas) e pergunta "Atualizar agora?".
Para procurar na hora: menu **Ajuda, Verificar atualizações**. A opção de procurar ao abrir pode ser desligada no mesmo menu.

As versões saem em [Releases](https://github.com/nihause/email/releases). O programa baixa o pacote do seu sistema,
confere o SHA-256 e só então instala por cima, preservando contas e contatos (que ficam fora da pasta do programa).
No Windows instalado, ele roda o próprio instalador em modo silencioso, que espera o programa fechar, atualiza e abre de novo.
Na versão portátil (zip) ele copia os arquivos por cima da pasta, que precisa ser gravável.

## Conectar uma conta Gmail

O Gmail não aceita a senha normal em programas. Use uma senha de app:

1. Na conta Google, ative a verificação em duas etapas.
2. Gere a senha em https://myaccount.google.com/apppasswords
3. No programa, abra Contas, informe o e-mail e cole a senha. O programa testa o login antes de salvar.

Você pode cadastrar várias contas e trocar entre elas na lateral.

## O que faz

- Várias contas, pastas e marcadores do Gmail, com contagem de não lidas
- Pesquisa com a sintaxe do Gmail (`from:`, `has:attachment`, `after:2026/1/1`, `in:anywhere`) e filtros rápidos
- Ler (HTML sem scripts), baixar anexos
- Nova mensagem, responder, responder a todos, encaminhar (com anexos), Cc e Cco, anexar por botão ou arrastando
- Texto formatado (negrito, itálico, sublinhado, listas, link), assinatura por conta, autocompletar contatos
- Rascunhos salvos no Gmail (automático a cada minuto), arquivar, excluir, spam, mover, estrela, lida/não lida
- Atualiza a lista sozinho a cada 60 segundos

Atalhos: Ctrl+N nova, Ctrl+R responder, Ctrl+Shift+R responder a todos, Ctrl+Shift+F encaminhar, E arquivar,
Delete excluir, Ctrl+U lida/não lida, F5 atualizar, Ctrl+F pesquisar, Ctrl+Enter enviar.

## Onde ficam os dados

Windows `%APPDATA%\SistemaEmail`, Linux `~/.config/sistema-email` (muda com `SISTEMA_EMAIL_DADOS`).
Contém `contas.json` (contas, assinatura e, se não houver `keyring`, a senha de app em texto, com permissão
restrita no Linux), `contatos.json`, `preferencias.json` e `registro.log` (eventos e erros, sem conteúdo de mensagem).
Com `pip install keyring` a senha vai para o chaveiro do sistema e sai do arquivo. Os e-mails ficam só no Gmail.

## Limites conhecidos

- Não mostra conversas agrupadas, nem calendário, contatos completos, regras ou envio agendado
- Arquivar e mover usam os comandos IMAP do Gmail; mensagens marcadas "para apagar" por outro programa na mesma pasta
  podem sumir junto se o servidor não oferecer `UIDPLUS`
- Anexos somam no máximo 25 MB (limite do Gmail)

## Para quem desenvolve

```
python -m unittest discover -s tests      # testes, sem rede, com um servidor IMAP de mentira
python tools/gerar_icone.py               # refaz os ícones
python tools/empacotar.py                 # gera pacotes/<versão>/ (Setup.exe, zip portátil, Linux tar.gz, SHA256SUMS.txt)
```

O instalador do Windows usa o Inno Setup 6 (`instalador/email.iss`; `winget install JRSoftware.InnoSetup`).
Para lançar uma versão: aumente `VERSAO` em `app/versao.py`, rode `tools/empacotar.py` e publique uma release no GitHub
com a tag `v<versão>` anexando os três pacotes e o `SHA256SUMS.txt`. É isso que os programas instalados enxergam.
