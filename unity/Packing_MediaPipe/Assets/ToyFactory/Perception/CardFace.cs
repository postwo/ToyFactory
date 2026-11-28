using System.Text.RegularExpressions;

namespace ToyFactory.Perception
{
    /// <summary>카드 한 면. 인식 서버의 card_id (예: card_16_a)를 나눈 것</summary>
    public readonly struct CardFace
    {
        static readonly Regex k_Pattern = new Regex(@"^card_(\d{1,4})_([ab])$");

        public readonly int Number;
        public readonly string Side;

        public CardFace(int number, string side)
        {
            Number = number;
            Side = side;
        }

        public static bool TryParse(string cardId, out CardFace face)
        {
            Match match = k_Pattern.Match(cardId ?? string.Empty);
            if (!match.Success)
            {
                face = default;
                return false;
            }

            face = new CardFace(int.Parse(match.Groups[1].Value), match.Groups[2].Value);
            return true;
        }

        public override string ToString() => $"card_{Number:00}_{Side}";
    }
}
