# Polymarket Insider Monitor Bot

Monitor Polymarket for potential "insider" bets and get tiered Discord alerts.

## Features

- 🎯 **Smart Base Filtering**: BUY trades only, bet > $999, price < $0.70
- 🏀 **Sports Exclusion**: Auto-filters NBA, NFL, NHL, MLB, and other sports markets
- 📉 **Crypto Updown Exclusion**: Filters out BTC, ETH, SOL, XRP price prediction markets
- 🐋 **Tier 1 High-Value**: bet > $9,999 (no user history check)
- 🔥 **Tier 2 Low-Activity**: user lifetime bets ≤ 20
- ⚡ **Optimized Lookups**: Skip user API calls for Tier 1 trades
- 🔄 **Real-time Polling**: 5-second intervals with duplicate detection
- 📊 **10 Discord Channels**: Precise routing based on price/bet/user criteria

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env with your Discord webhook URLs

# Run
python -m src.main

# Test mode (no Discord sends)
python -m src.main --dry-run --log-level DEBUG
```

## Alert Tiers

### Tier 1: High-Value Bets (bet > $9,999)

| Channel | Condition | Rule Label |
|---------|-----------|------------|
| 1 | price < $0.70 | HIGHVAL_70C |
| 2 | price < $0.50 | HIGHVAL_50C |
| 3 | price < $0.20 | HIGHVAL_20C_A |
| 4 | price < $0.20 | HIGHVAL_20C_B |
| 5 | price < $0.10 | HIGHVAL_10C |

### Tier 2: Low-Activity Wallets (user ≤ 20 bets)

| Channel | Condition | Rule Label |
|---------|-----------|------------|
| 6 | price < $0.20, bet > $999 | LOW_ACT_20C_1K |
| 7 | price < $0.10, bet > $999 | LOW_ACT_10C_1K |
| 8 | price < $0.20, bet > $4,999 | LOW_ACT_20C_5K |
| 9 | price < $0.20, bet > $9,999 | LOW_ACT_20C_10K |
| 10 | price < $0.10, bet > $9,999 | LOW_ACT_10C_10K |

## Configuration

See `.env.example` for all options. Key variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `WEBHOOK_CHANNEL_1` to `_10` | required | Discord webhooks for each tier |
| `DISCORD_WEBHOOK_URL` | optional | Status messages webhook |
| `MIN_BET_USD` | 999 | Base minimum bet |
| `MAX_PRICE` | 0.70 | Base maximum price |
| `MAX_USER_BETS` | 20 | Tier 2 user limit |
| `TIER1_BET_THRESHOLD` | 9999 | High-value bet threshold |
| `EXCLUDE_SPORTS` | true | Filter out sports markets (NBA, NFL, etc.) |
| `EXCLUDE_CRYPTO_UPDOWN` | true | Filter out crypto updown markets (BTC, ETH, etc.) |

## Project Structure

```
polymarket_monitor/
├── src/
│   ├── api/              # Polymarket API clients
│   ├── services/
│   │   ├── routing.py    # TierRouter & AlertTier enum
│   │   ├── discord.py    # TieredDiscordNotifier
│   │   ├── filter.py     # BaseBetFilter
│   │   ├── monitor.py    # Main polling loop
│   │   └── cache.py      # TTL cache for user data
│   ├── models.py         # Data models
│   ├── config.py         # WebhookConfig & Config
│   └── main.py           # Entry point
├── .env.example          # Configuration template
├── requirements.txt      # Dependencies
└── README.md
```

## Routing Logic

1. **Base Filter**: Trade must be BUY, price < $0.70, bet > $999
2. **Tier 1 Check**: If bet > $9,999 → route by price (no user lookup)
3. **Tier 2 Check**: If user bets ≤ 20 → route by price + bet amount
4. **Most Specific Wins**: Lower price and higher bet take priority
5. **Single Channel**: Each trade goes to exactly ONE channel (except 3+4)

## License

MIT
