from attr_target import attrOnlyHelper


class Obj:
    pass


def use():
    obj = Obj()
    obj.attrOnlyHelper()
    Obj.attrOnlyHelper(obj)
