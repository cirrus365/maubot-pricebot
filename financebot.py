from typing import Optional, Type, List

from mautrix.util.config import BaseProxyConfig, ConfigUpdateHelper
from maubot import Plugin, MessageEvent
from maubot.handlers import command

# not necessary, as it's imported by maubot already
#import asyncio
#import aiohttp
import json
import pytz
from datetime import datetime, timedelta
import re
import time
import yfinance as yf

class Config(BaseProxyConfig):
    def do_update(self, helper: ConfigUpdateHelper) -> None:
        helper.copy("stocktrigger")
        helper.copy("cryptotrigger")
        helper.copy("pricetrigger")
        helper.copy("clocktrigger")

class FinanceBot(Plugin):
    async def start(self) -> None:
        await super().start()
        self.config.load_and_update()
        # Initialize rate limiting for Yahoo Finance
        self.last_yahoo_request = 0
        self.yahoo_min_interval = 2  # Minimum 2 seconds between requests

    @classmethod
    def get_config_class(cls) -> Type[BaseProxyConfig]:
        return Config

    @command.new(name=lambda self: self.config["stocktrigger"],
            help="Look up information about a stock by its ticker symbol")
    @command.argument("ticker", pass_raw=True, required=False)
    async def stock_handler(self, evt: MessageEvent, ticker: str = None) -> None:
        await evt.mark_read()

        # If no ticker provided, show market summary
        if not ticker or ticker.strip() == "":
            # Rate limiting for Yahoo Finance API
            current_time = time.time()
            time_since_last = current_time - self.last_yahoo_request
            if time_since_last < self.yahoo_min_interval:
                wait_time = self.yahoo_min_interval - time_since_last
                await evt.respond(f"Please wait {wait_time:.1f} seconds before making another stock request.")
                return
            
            self.last_yahoo_request = current_time
            
            # Define popular stocks and indices to show
            market_symbols = [
                ("^GSPC", "S&P 500"),
                ("^DJI", "Dow Jones"),
                ("^IXIC", "NASDAQ"),
                ("AAPL", "Apple"),
                ("MSFT", "Microsoft"),
                ("GOOGL", "Google"),
                ("AMZN", "Amazon"),
                ("TSLA", "Tesla"),
                ("NVDA", "NVIDIA"),
                ("META", "Meta")
            ]
            
            response_lines = ["<b>📈 Market Summary</b>", ""]
            
            for symbol, name in market_symbols:
                try:
                    stock = yf.Ticker(symbol)
                    fast_info = stock.fast_info
                    
                    current_price = fast_info.last_price
                    previous_close = fast_info.previous_close
                    
                    if current_price and previous_close:
                        change = current_price - previous_close
                        change_percent = (change / previous_close) * 100
                        
                        # Format price based on whether it's an index or stock
                        if symbol.startswith("^"):
                            price_str = f"{current_price:,.0f}"
                        else:
                            price_str = f"${current_price:.2f}"
                        
                        # Color and arrow for change
                        if change < 0:
                            color = "red"
                            arrow = "↓"
                        else:
                            color = "green"
                            arrow = "↑"
                        
                        response_lines.append(
                            f"<b>{name}</b> ({symbol}): {price_str} <font color=\"{color}\">{arrow} {change_percent:+.2f}%</font>"
                        )
                    else:
                        response_lines.append(f"<b>{name}</b> ({symbol}): Data unavailable")
                        
                except Exception as e:
                    self.log.debug(f"Failed to get data for {symbol}: {e}")
                    continue
            
            if len(response_lines) > 2:  # Has header + empty line + at least one stock
                response_lines.append("")
                response_lines.append(f"<i>Use !{self.config['stocktrigger']} SYMBOL for detailed info</i>")
                await evt.respond("<br />".join(response_lines), allow_html=True)
            else:
                await evt.respond("Unable to fetch market data at this time. Please try again later.")
            
            return

        if ticker.lower() == "help":
            await evt.mark_read()

            await evt.respond("Look up information about a stock using its ticker symbol, for example: <br />\
                            <code>!" + self.config["stocktrigger"] + " tsla</code>", allow_html=True)
            return None

        tickerUpper = ticker.upper()
        
        # Rate limiting for Yahoo Finance API
        current_time = time.time()
        time_since_last = current_time - self.last_yahoo_request
        if time_since_last < self.yahoo_min_interval:
            wait_time = self.yahoo_min_interval - time_since_last
            await evt.respond(f"Please wait {wait_time:.1f} seconds before making another stock request.")
            return
        
        self.last_yahoo_request = current_time
        
        try:
            # Use yfinance to get stock data
            stock = yf.Ticker(tickerUpper)
            
            # Get stock info
            info = stock.info
            
            # Check if we got valid data
            if not info or 'regularMarketPrice' not in info:
                # Try to get basic quote data if info is limited
                try:
                    # Get current data from fast_info
                    fast_info = stock.fast_info
                    current_price = fast_info.last_price
                    previous_close = fast_info.previous_close
                    
                    if current_price is None or current_price == 0:
                        await evt.respond("No results, double check that you've chosen a real ticker symbol")
                        return
                    
                    # Calculate basic change
                    change = current_price - previous_close
                    change_percent = (change / previous_close) * 100 if previous_close else 0
                    
                    # Get basic info
                    symbol = tickerUpper
                    company_name = info.get('longName', info.get('shortName', symbol))
                    currency = info.get('currency', 'USD')
                    exchange = info.get('exchange', 'N/A')
                    
                    # Try to get additional data
                    market_cap = fast_info.market_cap if hasattr(fast_info, 'market_cap') else info.get('marketCap', 0)
                    open_price = info.get('open', info.get('regularMarketOpen', current_price))
                    high_52w = info.get('fiftyTwoWeekHigh', 0)
                    low_52w = info.get('fiftyTwoWeekLow', 0)
                    pe_ratio = info.get('trailingPE', info.get('forwardPE', 'N/A'))
                    
                except Exception as e:
                    await evt.respond("No results, double check that you've chosen a real ticker symbol")
                    self.log.exception(e)
                    return
            else:
                # Extract data from info
                current_price = info.get('regularMarketPrice', info.get('currentPrice', 0))
                previous_close = info.get('regularMarketPreviousClose', info.get('previousClose', 0))
                
                if current_price == 0 or current_price is None:
                    # Try fast_info as fallback
                    try:
                        fast_info = stock.fast_info
                        current_price = fast_info.last_price
                        previous_close = fast_info.previous_close
                    except:
                        await evt.respond("No results, double check that you've chosen a real ticker symbol")
                        return
                
                # Calculate change
                change = current_price - previous_close
                change_percent = (change / previous_close) * 100 if previous_close else 0
                
                # Get company information
                symbol = info.get('symbol', tickerUpper)
                company_name = info.get('longName', info.get('shortName', symbol))
                currency = info.get('currency', 'USD')
                exchange = info.get('exchange', 'N/A')
                
                # Get additional data
                market_cap = info.get('marketCap', 0)
                open_price = info.get('open', info.get('regularMarketOpen', current_price))
                high_52w = info.get('fiftyTwoWeekHigh', 0)
                low_52w = info.get('fiftyTwoWeekLow', 0)
                pe_ratio = info.get('trailingPE', info.get('forwardPE', 'N/A'))
            
            # Format market cap
            market_cap_str = "N/A"
            if market_cap and market_cap > 0:
                if market_cap >= 1e12:
                    market_cap_str = f"${market_cap/1e12:.2f}T"
                elif market_cap >= 1e9:
                    market_cap_str = f"${market_cap/1e9:.2f}B"
                elif market_cap >= 1e6:
                    market_cap_str = f"${market_cap/1e6:.2f}M"
                else:
                    market_cap_str = f"${market_cap:.2f}"
            
            # Format PE ratio
            if pe_ratio != 'N/A' and pe_ratio is not None:
                pe_ratio = f"{pe_ratio:.2f}"
            else:
                pe_ratio = "N/A"
                
        except Exception as e:
            await evt.respond("No results, double check that you've chosen a real ticker symbol")
            self.log.exception(e)
            return None
        
        if change < 0:
            color = "red"
            arrow = "↓"
        else:
            color = "green"
            arrow = "↑"

        prettyMessage = "<br />".join(
                [
                    f"<b>Current data for <a href=\"https://finance.yahoo.com/quote/{tickerUpper}\">\
                            {company_name}</a> ({symbol}):</b>" ,
                    f"",
                    f"<b>Price:</b> <font color=\"{color}\">${current_price:.2f}, \
                            {arrow}{change_percent:+.2f}%</font> from previous close @ ${previous_close:.2f}",
                    f"<b>Open:</b> ${open_price:.2f}",
                    f"<b>52 Week High:</b> ${high_52w:.2f}" if high_52w > 0 else "",
                    f"<b>52 Week Low:</b> ${low_52w:.2f}" if low_52w > 0 else "",
                    f"<b>Exchange:</b> {exchange}",
                    f"<b>Market Cap:</b> {market_cap_str}",
                    f"<b>P/E Ratio:</b> {pe_ratio}"
                ]
            )
        
        # Remove empty lines
        prettyMessage = "<br />".join([line for line in prettyMessage.split("<br />") if line])
        
        await evt.respond(prettyMessage, allow_html=True)

    @command.new(name=lambda self: self.config["cryptotrigger"], 
            help="Look up cryptocurrency price and changes.")
    @command.argument("symbol", pass_raw=True, required=True)
    async def crypto_handler(self, evt: MessageEvent, symbol: str) -> None:
        """Handle crypto price requests using CoinGecko API."""
        args = symbol.split()
        if not args:
            await evt.respond("Please provide a cryptocurrency symbol (e.g., !hodl BTC)")
            return

        symbol = args[0].upper()
        vs_currency = args[1].lower() if len(args) > 1 else "usd"

        # Map common symbols to CoinGecko IDs
        symbol_to_id = {
            'BTC': 'bitcoin',
            'ETH': 'ethereum',
            'BNB': 'binancecoin',
            'XRP': 'ripple',
            'ADA': 'cardano',
            'DOGE': 'dogecoin',
            'SOL': 'solana',
            'DOT': 'polkadot',
            'MATIC': 'matic-network',
            'SHIB': 'shiba-inu',
            'TRX': 'tron',
            'AVAX': 'avalanche-2',
            'UNI': 'uniswap',
            'ATOM': 'cosmos',
            'LTC': 'litecoin',
            'LINK': 'chainlink',
            'XLM': 'stellar',
            'ALGO': 'algorand',
            'VET': 'vechain',
            'NEAR': 'near',
            'FIL': 'filecoin',
            'HBAR': 'hedera',
            'APT': 'aptos',
            'ARB': 'arbitrum',
            'OP': 'optimism',
            'INJ': 'injective-protocol',
            'USDT': 'tether',
            'USDC': 'usd-coin',
            'BUSD': 'binance-usd',
            'DAI': 'dai',
            'TUSD': 'true-usd',
            'USDD': 'usdd',
            'FRAX': 'frax',
            'GUSD': 'gemini-dollar'
        }

        # Get the CoinGecko ID for the symbol
        coin_id = symbol_to_id.get(symbol, symbol.lower())

        try:
            # Use CoinGecko API (free tier, no key required)
            # Get current price and 24h, 7d, 30d changes
            url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies={vs_currency}&include_market_cap=true&include_24hr_vol=true&include_24hr_change=true&include_last_updated_at=true"
            
            async with self.http.get(url) as response:
                if response.status != 200:
                    await evt.respond(f"Error fetching data: HTTP {response.status}")
                    return
                
                data = await response.json()
                
                if coin_id not in data:
                    # Try to search for the coin
                    search_url = f"https://api.coingecko.com/api/v3/search?query={symbol}"
                    async with self.http.get(search_url) as search_response:
                        if search_response.status == 200:
                            search_data = await search_response.json()
                            if search_data.get('coins'):
                                coin_id = search_data['coins'][0]['id']
                                # Retry with the found coin ID
                                async with self.http.get(f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies={vs_currency}&include_market_cap=true&include_24hr_vol=true&include_24hr_change=true&include_last_updated_at=true") as retry_response:
                                    if retry_response.status == 200:
                                        data = await retry_response.json()
                                    else:
                                        await evt.respond(f"No data found for {symbol}")
                                        return
                            else:
                                await evt.respond(f"No data found for {symbol}")
                                return
                        else:
                            await evt.respond(f"No data found for {symbol}")
                            return
                
                if coin_id not in data:
                    await evt.respond(f"No data found for {symbol}")
                    return
                
                coin_data = data[coin_id]
                
                # Get more detailed data including 7d and 30d changes
                detail_url = f"https://api.coingecko.com/api/v3/coins/markets?vs_currency={vs_currency}&ids={coin_id}&order=market_cap_desc&per_page=1&page=1&sparkline=false&price_change_percentage=24h,7d,30d"
                
                async with self.http.get(detail_url) as detail_response:
                    if detail_response.status == 200:
                        detail_data = await detail_response.json()
                        if detail_data and len(detail_data) > 0:
                            market_data = detail_data[0]
                            
                            current_price = market_data['current_price']
                            market_cap = market_data.get('market_cap', 0)
                            volume_24h = market_data.get('total_volume', 0)
                            high_24h = market_data.get('high_24h', 0)
                            low_24h = market_data.get('low_24h', 0)
                            price_change_24h = market_data.get('price_change_24h', 0)
                            price_change_pct_24h = market_data.get('price_change_percentage_24h', 0)
                            price_change_pct_7d = market_data.get('price_change_percentage_7d_in_currency', 0)
                            price_change_pct_30d = market_data.get('price_change_percentage_30d_in_currency', 0)
                            name = market_data.get('name', symbol)
                            symbol_display = market_data.get('symbol', symbol).upper()
                            
                            # Format the changes with appropriate colors and arrows
                            def format_change(pct):
                                if pct > 0:
                                    return f"<font color='green'>+{pct:.2f}% ↑</font>"
                                elif pct < 0:
                                    return f"<font color='red'>{pct:.2f}% ↓</font>"
                                return f"{pct:.2f}%"
                            
                            # Format large numbers
                            def format_large_number(num):
                                if num >= 1_000_000_000:
                                    return f"{num/1_000_000_000:.2f}B"
                                elif num >= 1_000_000:
                                    return f"{num/1_000_000:.2f}M"
                                elif num >= 1_000:
                                    return f"{num/1_000:.2f}K"
                                else:
                                    return f"{num:.2f}"
                            
                            # Format price based on value
                            if current_price >= 1:
                                price_str = f"{current_price:,.2f}"
                            elif current_price >= 0.01:
                                price_str = f"{current_price:.4f}"
                            else:
                                price_str = f"{current_price:.8f}"
                            
                            vs_upper = vs_currency.upper()
                            
                            # Create the response message
                            response_lines = [
                                f"<b>{name} ({symbol_display})</b>",
                                f"",
                                f"<b>Price:</b> {price_str} {vs_upper}",
                                f"<b>24h Change:</b> {format_change(price_change_pct_24h)}",
                                f"<b>7d Change:</b> {format_change(price_change_pct_7d)}",
                                f"<b>30d Change:</b> {format_change(price_change_pct_30d)}",
                                f"",
                                f"<b>24h High:</b> {high_24h:,.2f} {vs_upper}",
                                f"<b>24h Low:</b> {low_24h:,.2f} {vs_upper}",
                                f"<b>24h Volume:</b> {format_large_number(volume_24h)} {vs_upper}",
                                f"<b>Market Cap:</b> {format_large_number(market_cap)} {vs_upper}"
                            ]
                            
                            response = "<br />".join(response_lines)
                            await evt.respond(response, allow_html=True)
                            return
                
                # Fallback to simple data if detailed data fails
                current_price = coin_data.get(vs_currency, 0)
                price_change_pct_24h = coin_data.get(f'{vs_currency}_24h_change', 0)
                volume_24h = coin_data.get(f'{vs_currency}_24h_vol', 0)
                market_cap = coin_data.get(f'{vs_currency}_market_cap', 0)
                
                # Format the change
                if price_change_pct_24h > 0:
                    change_str = f"<font color='green'>+{price_change_pct_24h:.2f}% ↑</font>"
                elif price_change_pct_24h < 0:
                    change_str = f"<font color='red'>{price_change_pct_24h:.2f}% ↓</font>"
                else:
                    change_str = f"{price_change_pct_24h:.2f}%"
                
                vs_upper = vs_currency.upper()
                
                response = "<br />".join([
                    f"<b>{symbol}/{vs_upper}</b>",
                    f"",
                    f"Current: {current_price:,.2f} {vs_upper}",
                    f"24h Change: {change_str}",
                    f"24h Volume: {volume_24h:,.0f} {vs_upper}",
                    f"Market Cap: {market_cap:,.0f} {vs_upper}"
                ])
                
                await evt.respond(response, allow_html=True)

        except Exception as e:
            await evt.respond(f"Error fetching {symbol} data: {str(e)}")
            self.log.exception(e)

    @command.new(name=lambda self: self.config["pricetrigger"], 
            help="Convert currency amounts. Usage: !price <amount> <from> to <to> or !price <from> to <to> for major currencies")
    @command.argument("args", pass_raw=True, required=True)
    async def price_handler(self, evt: MessageEvent, args: str) -> None:
        """Handle currency conversion requests using Frankfurter API."""
        await evt.mark_read()
        
        # Parse the input - support formats like:
        # !price 100 USD to NZD
        # !price USD to NZD (shows major currency amounts)
        args_lower = args.lower()
        
        # Try to parse with amount
        amount_pattern = r'^(\d+(?:\.\d+)?)\s+([A-Za-z]{3})\s+to\s+([A-Za-z]{3})$'
        amount_match = re.match(amount_pattern, args.strip())
        
        # Try to parse without amount (for major currencies display)
        currency_pattern = r'^([A-Za-z]{3})\s+to\s+([A-Za-z]{3})$'
        currency_match = re.match(currency_pattern, args.strip())
        
        if amount_match:
            amount = float(amount_match.group(1))
            from_currency = amount_match.group(2).upper()
            to_currency = amount_match.group(3).upper()
            show_major = False
        elif currency_match:
            amount = 1.0
            from_currency = currency_match.group(1).upper()
            to_currency = currency_match.group(2).upper()
            show_major = True
        else:
            await evt.respond("Invalid format. Use: <br />\
                            <code>!price 100 USD to NZD</code> or<br />\
                            <code>!price USD to NZD</code> (for major currency amounts)", allow_html=True)
            return
        
        try:
            # Use Frankfurter API for currency conversion (no API key needed)
            # First, get the latest rates
            if from_currency == to_currency:
                await evt.respond(f"Same currency conversion: 1 {from_currency} = 1 {to_currency}")
                return
            
            # Frankfurter API endpoint for latest rates
            url = f"https://api.frankfurter.app/latest?from={from_currency}&to={to_currency}"
            
            async with self.http.get(url) as response:
                if response.status == 404:
                    await evt.respond(f"Currency not found. Please check that {from_currency} and {to_currency} are valid currency codes.")
                    return
                elif response.status != 200:
                    await evt.respond(f"Error fetching exchange rate: HTTP {response.status}")
                    return
                
                data = await response.json()
                
                if "error" in data:
                    await evt.respond(f"Error: {data['error']}")
                    return
                
                if to_currency not in data.get("rates", {}):
                    await evt.respond(f"No exchange rate data found for {from_currency}/{to_currency}")
                    return
                
                exchange_rate = data["rates"][to_currency]
                date = data["date"]
                
                converted_amount = amount * exchange_rate
                
                if show_major:
                    # Show conversion for major amounts
                    major_amounts = [1, 10, 100, 1000, 10000]
                    
                    response_lines = [
                        f"<b>Currency Conversion: {from_currency} to {to_currency}</b>",
                        f"Exchange Rate: 1 {from_currency} = {exchange_rate:.4f} {to_currency}",
                        f"Last Updated: {date}",
                        f"",
                        "<b>Common Amounts:</b>"
                    ]
                    
                    for amt in major_amounts:
                        converted = amt * exchange_rate
                        response_lines.append(f"{amt:,} {from_currency} = {converted:,.2f} {to_currency}")
                    
                    # Also get historical data for trend
                    try:
                        # Get 30 days ago rate for comparison
                        thirty_days_ago = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
                        hist_url = f"https://api.frankfurter.app/{thirty_days_ago}?from={from_currency}&to={to_currency}"
                        
                        async with self.http.get(hist_url) as hist_response:
                            if hist_response.status == 200:
                                hist_data = await hist_response.json()
                                if to_currency in hist_data.get("rates", {}):
                                    hist_rate = hist_data["rates"][to_currency]
                                    rate_change = exchange_rate - hist_rate
                                    rate_change_pct = (rate_change / hist_rate) * 100
                                    
                                    if rate_change > 0:
                                        trend = f"<font color='green'>↑ +{rate_change_pct:.2f}%</font>"
                                    elif rate_change < 0:
                                        trend = f"<font color='red'>↓ {rate_change_pct:.2f}%</font>"
                                    else:
                                        trend = "→ 0.00%"
                                    
                                    response_lines.append(f"")
                                    response_lines.append(f"30-day trend: {trend}")
                    except:
                        pass  # Ignore errors in historical data fetch
                    
                    response = "<br />".join(response_lines)
                else:
                    # Show single conversion
                    response = "<br />".join([
                        f"<b>Currency Conversion</b>",
                        f"",
                        f"{amount:,.2f} {from_currency} = <b>{converted_amount:,.2f} {to_currency}</b>",
                        f"",
                        f"Exchange Rate: 1 {from_currency} = {exchange_rate:.4f} {to_currency}",
                        f"Last Updated: {date}"
                    ])
                
                await evt.respond(response, allow_html=True)
                
        except Exception as e:
            await evt.respond(f"Error converting currency: {str(e)}")
            self.log.exception(e)

    @command.new(name=lambda self: self.config["clocktrigger"], 
            help="Show current time in one or more cities. Usage: !clock <city> or !clock <city1>, <city2>, ... or !clock for UTC")
    @command.argument("cities", pass_raw=True, required=False)
    async def clock_handler(self, evt: MessageEvent, cities: str = None) -> None:
        """Handle timezone/clock requests for multiple cities."""
        await evt.mark_read()
        
        # If no cities provided, show UTC time
        if not cities or cities.strip() == "":
            current_utc = datetime.now(pytz.UTC)
            time_str = current_utc.strftime("%I:%M %p")
            date_str = current_utc.strftime("%A, %B %d, %Y")
            
            response = f"<b>Current UTC Time</b><br />{time_str} - {date_str}"
            await evt.respond(response, allow_html=True)
            return
        
        # Split cities by comma and clean up
        city_list = [city.strip() for city in cities.split(',')]
        
        # Common city to timezone mappings
        city_timezones = {
            # Americas
            'new york': 'America/New_York',
            'nyc': 'America/New_York',
            'los angeles': 'America/Los_Angeles',
            'la': 'America/Los_Angeles',
            'chicago': 'America/Chicago',
            'toronto': 'America/Toronto',
            'vancouver': 'America/Vancouver',
            'mexico city': 'America/Mexico_City',
            'sao paulo': 'America/Sao_Paulo',
            'buenos aires': 'America/Argentina/Buenos_Aires',
            'santiago': 'America/Santiago',
            'denver': 'America/Denver',
            'phoenix': 'America/Phoenix',
            'seattle': 'America/Los_Angeles',
            'boston': 'America/New_York',
            'miami': 'America/New_York',
            'atlanta': 'America/New_York',
            'dallas': 'America/Chicago',
            'houston': 'America/Chicago',
            
            # Europe
            'london': 'Europe/London',
            'paris': 'Europe/Paris',
            'berlin': 'Europe/Berlin',
            'madrid': 'Europe/Madrid',
            'rome': 'Europe/Rome',
            'amsterdam': 'Europe/Amsterdam',
            'brussels': 'Europe/Brussels',
            'vienna': 'Europe/Vienna',
            'stockholm': 'Europe/Stockholm',
            'oslo': 'Europe/Oslo',
            'copenhagen': 'Europe/Copenhagen',
            'helsinki': 'Europe/Helsinki',
            'athens': 'Europe/Athens',
            'warsaw': 'Europe/Warsaw',
            'prague': 'Europe/Prague',
            'budapest': 'Europe/Budapest',
            'lisbon': 'Europe/Lisbon',
            'dublin': 'Europe/Dublin',
            'zurich': 'Europe/Zurich',
            'moscow': 'Europe/Moscow',
            'kiev': 'Europe/Kiev',
            'istanbul': 'Europe/Istanbul',
            
            # Asia
            'tokyo': 'Asia/Tokyo',
            'beijing': 'Asia/Shanghai',
            'shanghai': 'Asia/Shanghai',
            'hong kong': 'Asia/Hong_Kong',
            'singapore': 'Asia/Singapore',
            'seoul': 'Asia/Seoul',
            'bangkok': 'Asia/Bangkok',
            'jakarta': 'Asia/Jakarta',
            'manila': 'Asia/Manila',
            'taipei': 'Asia/Taipei',
            'kuala lumpur': 'Asia/Kuala_Lumpur',
            'new delhi': 'Asia/Kolkata',
            'delhi': 'Asia/Kolkata',
            'mumbai': 'Asia/Kolkata',
            'bangalore': 'Asia/Kolkata',
            'kolkata': 'Asia/Kolkata',
            'dubai': 'Asia/Dubai',
            'tel aviv': 'Asia/Tel_Aviv',
            'jerusalem': 'Asia/Jerusalem',
            'riyadh': 'Asia/Riyadh',
            'karachi': 'Asia/Karachi',
            'dhaka': 'Asia/Dhaka',
            'ho chi minh': 'Asia/Ho_Chi_Minh',
            'hanoi': 'Asia/Ho_Chi_Minh',
            
            # Oceania
            'sydney': 'Australia/Sydney',
            'melbourne': 'Australia/Melbourne',
            'brisbane': 'Australia/Brisbane',
            'perth': 'Australia/Perth',
            'adelaide': 'Australia/Adelaide',
            'auckland': 'Pacific/Auckland',
            'wellington': 'Pacific/Auckland',
            'christchurch': 'Pacific/Auckland',
            'fiji': 'Pacific/Fiji',
            'honolulu': 'Pacific/Honolulu',
            
            # Africa
            'cairo': 'Africa/Cairo',
            'johannesburg': 'Africa/Johannesburg',
            'cape town': 'Africa/Johannesburg',
            'lagos': 'Africa/Lagos',
            'nairobi': 'Africa/Nairobi',
            'casablanca': 'Africa/Casablanca',
            
            # UTC
            'utc': 'UTC',
            'gmt': 'GMT'
        }
        
        response_lines = []
        current_utc = datetime.now(pytz.UTC)
        
        for city in city_list:
            city_lower = city.lower().strip()
            
            # Try to find the timezone for the city
            timezone_str = None
            
            # First check our mapping
            if city_lower in city_timezones:
                timezone_str = city_timezones[city_lower]
            else:
                # Try to find it in pytz timezones (for format like "America/New_York")
                # Replace spaces with underscores and try different formats
                possible_formats = [
                    city,
                    city.replace(' ', '_'),
                    f"America/{city.replace(' ', '_')}",
                    f"Europe/{city.replace(' ', '_')}",
                    f"Asia/{city.replace(' ', '_')}",
                    f"Africa/{city.replace(' ', '_')}",
                    f"Australia/{city.replace(' ', '_')}",
                    f"Pacific/{city.replace(' ', '_')}"
                ]
                
                for format_try in possible_formats:
                    if format_try in pytz.all_timezones:
                        timezone_str = format_try
                        break
            
            if timezone_str:
                try:
                    tz = pytz.timezone(timezone_str)
                    local_time = current_utc.astimezone(tz)
                    
                    # Format the time nicely
                    time_str = local_time.strftime("%I:%M %p")
                    date_str = local_time.strftime("%A, %B %d, %Y")
                    timezone_name = local_time.strftime("%Z")
                    utc_offset = local_time.strftime("%z")
                    
                    # Format UTC offset nicely
                    if utc_offset:
                        utc_offset = f"UTC{utc_offset[:3]}:{utc_offset[3:]}"
                    
                    # Capitalize city name properly
                    city_display = ' '.join(word.capitalize() for word in city.split())
                    
                    response_lines.append(f"<b>{city_display}</b>: {time_str} - {date_str} ({timezone_name} {utc_offset})")
                    
                except Exception as e:
                    response_lines.append(f"<b>{city}</b>: Error getting time - {str(e)}")
            else:
                response_lines.append(f"<b>{city}</b>: Unknown city/timezone")
        
        if response_lines:
            response = "<br />".join(response_lines)
        else:
            response = "No valid cities provided. Try: !clock London or !clock New York, Tokyo, Sydney"
        
        await evt.respond(response, allow_html=True)
