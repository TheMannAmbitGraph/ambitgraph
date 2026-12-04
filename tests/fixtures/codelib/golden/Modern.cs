global using System.Text;

using System;
using System.Collections.Generic;

// A file-scoped namespace: one declaration, no braces, everything below it.
namespace Fixture.Modern;

/**
 * A block-form documentation comment.
 */
public class Reader
{
    public event EventHandler Ready
    {
        add { }
        remove { }
    }

    public int this[string key] => key.Length;

    public void Scan()
    {
        // A using statement: a disposal scope, not a directive.
        using (var source = new System.IO.StringReader("text"))
        {
            source.Read();
        }
    }
}

public class Cache<TKey, TValue>
    where TKey : notnull
    where TValue : class
{
    private readonly Dictionary<TKey, TValue> _items = new();

    public TValue Get(TKey key) => _items[key];
}
