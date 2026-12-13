import re
import sys
from typing import TextIO

from antlr4 import InputStream, Lexer
from antlr4.Token import CommonToken

from .Python3Parser import Python3Parser

INCONSISTENT_DEDENT_MESSAGE = "inconsistent dedent"


class Python3LexerBase(Lexer):
    NEW_LINE_PATTERN = re.compile('[^\r\n\f]+')
    SPACES_PATTERN = re.compile('[\r\n\f]+')

    def __init__(self, input: InputStream, output: TextIO = sys.stdout):
        super().__init__(input, output)
        self.tokens = []
        self.indents = []
        self.opened = 0

    def reset(self):
        self.tokens = []
        self.indents = []
        self.opened = 0
        super().reset()

    def emitToken(self, token):
        self._token = token
        self.tokens.append(token)

    def nextToken(self):
        if self._input.LA(1) == Python3Parser.EOF and len(self.indents) != 0:
            self.tokens = [token for token in self.tokens if token.type != Python3Parser.EOF]
            self.emitToken(self.commonToken(Python3Parser.NEWLINE, '\n'))
            while len(self.indents) != 0:
                self.emitToken(self.createDedent())
                self.indents.pop()
            self.emitToken(self.commonToken(Python3Parser.EOF, '<EOF>'))

        next_token = super().nextToken()
        return next_token if len(self.tokens) == 0 else self.tokens.pop(0)

    def createDedent(self):
        return self.commonToken(Python3Parser.DEDENT, '')

    def commonToken(self, type_: int, text: str):
        stop = self.getCharIndex() - 1
        start = stop if text == '' else stop - len(text) + 1
        return CommonToken(self._tokenFactorySourcePair, type_, Lexer.DEFAULT_TOKEN_CHANNEL, start, stop)

    def getIndentationCount(self, whitespace: str):
        count = 0
        for character in whitespace:
            if character == '\t':
                count += 8 - count % 8
            else:
                count += 1
        return count

    def atStartOfInput(self):
        return self.getCharIndex() == 0

    def openBrace(self):
        self.opened += 1

    def closeBrace(self):
        self.opened -= 1

    def onNewLine(self):
        new_line = self.NEW_LINE_PATTERN.sub('', self.text)
        spaces = self.SPACES_PATTERN.sub('', self.text)
        next_char = self._input.LA(1)
        next_next_char = self._input.LA(2)

        if self.opened > 0 or (next_next_char != -1 and next_char in (10, 13, 35)):
            self.skip()
        else:
            newline_token = self.commonToken(Python3Parser.NEWLINE, new_line)
            newline_token.line = self._tokenStartLine
            newline_token.column = self._tokenStartColumn
            self.emitToken(newline_token)
            indent = self.getIndentationCount(spaces)
            previous = 0 if len(self.indents) == 0 else self.indents[-1]

            if indent == previous:
                self.skip()
            elif indent > previous:
                self.indents.append(indent)
                self.emitToken(self.commonToken(Python3Parser.INDENT, spaces))
            else:
                while len(self.indents) > 0 and self.indents[-1] > indent:
                    self.emitToken(self.createDedent())
                    self.indents.pop()
                current = self.indents[-1] if self.indents else 0
                if current != indent:
                    self.getErrorListenerDispatch().syntaxError(
                        self, None, self.line, indent, INCONSISTENT_DEDENT_MESSAGE, None
                    )
