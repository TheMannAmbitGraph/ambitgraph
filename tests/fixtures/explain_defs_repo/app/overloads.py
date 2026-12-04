"""Two classes that each define an undocumented method of the same name, at
different lines -- the key scheme (name@line) must keep the two apart."""


class First:
    def handle(self):
        return 1


class Second:
    def handle(self):
        return 2
