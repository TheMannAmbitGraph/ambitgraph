// A synthetic C# sample for the golden fixture repository.
// Every construct below exists so a scan of this file exercises a specific
// reader rule; nothing here is copied from any real project.

using System;
using static System.Math;
using Shorthand = System.Collections.Generic.List<int>;

#region Declarations

namespace Fixture.Sample
{
    /// <summary>Documents the shape below.</summary>
    /// <remarks>Second line of the same block.</remarks>
    [Serializable]
    public partial class Widget : IWidget
    {
        private readonly int _count;
        public event EventHandler Changed;

        /// <summary>A documented property.</summary>
        public int Count { get; set; }

        public int Doubled => _count * 2;

        public Widget(int count) { _count = count; }

        /// <summary>Doc separated from the declaration by an attribute.</summary>
        [Obsolete("superseded")]
        public void Reset() { }

        void IWidget.Describe() { }

        public int this[int index] => index;

        public static Widget operator +(Widget a, Widget b) => a;

        public static implicit operator int(Widget w) => w._count;

        ~Widget() { }
    }

    // The same type declared a second time: two rows, one type.
    public partial class Widget
    {
        public string Name { get; }
    }

    public interface IWidget
    {
        void Describe();
    }

    public struct Point { public int X; }

    public record Person(string First, string Last);

    public record struct Pair(int A, int B);

    public enum Color { Red, Green }

    public delegate void Notify(string message);

    public class Box<TItem> where TItem : class
    {
        public TItem Item { get; set; }
    }

    public class Pair<TFirst, TSecond> { }

    public static class Strings
    {
        // A verbatim literal that spans lines and contains comment syntax.
        // A reader that cannot span a newline blanks the middle line.
        public const string Verbatim = @"first line
// this is content, not a comment
/* this is also content */
last line";

        // A verbatim literal escapes a quote by doubling it, and a
        // backslash is an ordinary character.
        public const string Escaped = @"a""b // still content";
        public const string Path = @"C:\dir\";

        // A raw literal delimited by three quotes, spanning lines.
        public const string Raw = """
            // content, not a comment
            """;

        // A raw literal delimited by four quotes, containing three.
        public const string RawWide = """"
            contains """ inside
            """";

        // An interpolated literal whose hole contains a nested literal.
        public static string Hole(string host) => $"{Combine("http://host")}";

        // An interpolated verbatim literal spanning lines.
        public static readonly string Both = $@"x{1}// content
still content";

        public static string Combine(string value) => value;

        // A character literal, and an escaped quote character.
        public const char Tick = '\'';
        public const char Letter = 'x';
    }

    internal class Consumer
    {
        // A call with a receiver and a call without one.
        public void Run()
        {
            var widget = new Widget(1);
            widget.Reset();
            Helper();
        }

        void Helper() { }
    }
}

#endregion

#if DEBUG
namespace Fixture.Sample.Conditional
{
    public class OnlyInDebug { }
}
#else
namespace Fixture.Sample.Conditional
{
    public class OnlyInRelease { }
}
#endif
