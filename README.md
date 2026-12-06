# Gerador de Etiquetas A4

Programa para Windows que monta folhas A4 de etiquetas e adesivos para impressão e corte.

## Gerar Etiquetas

Escolha a arte, digite o número do pedido e salve o PDF. O número sai impresso na folha junto com o código de barras.

![Aba Gerar Etiquetas](docs/1-gerar-etiquetas.png)

## Designer

Monte a arte com texto, fontes, fundos e imagens. O botão **Gerar etiqueta** leva a arte para a primeira aba.

![Aba Designer](docs/2-designer.png)

## Modelos

Adesivos redondos (corte wave horizontal, em vai e vem) ou quadrados em vários tamanhos. Salva o PDF e o arquivo de corte PLT.

![Aba Modelos](docs/3-modelos.png)

## Bottons

Para máquina de botton de 32, 44 e 58 mm (papel cortado em 44, 54 e 70 mm). Escolha o tamanho e a arte, dê o nome e salve o PDF e o PLT. Na prévia, o círculo azul é a frente do botton e o verde é a área segura para texto.

![Aba Bottons](docs/4-bottons.png)

## Instalação

1. Instale o Python 3.12.
2. Na pasta do programa, rode `pip install -r requirements.txt`.
3. Abra o `Gerar Etiquetas.bat`.

Não altere o arquivo `gabarito/GABARITO A4 sem arte.pdf`: ele corresponde à faca de corte.
