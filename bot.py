import discord
from discord.ext import commands, tasks
from datetime import datetime, timedelta
import json
import os
import pytz

# ======== CONFIGURAÇÕES ========

# Fuso do SERVIDOR SA12 (ajuste depois de verificar no jogo)
SERVER_TZ = pytz.timezone('America/Sao_Paulo')  # UTC-3 (horário de Brasília)
# Seu fuso local (Irlanda)
LOCAL_TZ = pytz.timezone('Europe/Dublin')  # UTC+0 ou UTC+1 (verão)

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)

BOSS_DATA_FILE = 'boss_sa12.json'
ALERT_CHANNEL_NAME = 'boss-alerts'  # Nome do canal para notificações

# ======== DADOS DOS BOSSES - SA12 ========

# Bosses dinâmicos (registrados manualmente)
BOSS_RESPAWN_TIMES = {
    'praça_6f': {'nome': 'Boss da Praça 6F', 'respawn': 120, 'local': 'Praça 6F', 'nivel': 70},
    'phantasia': {'nome': 'Phantasia', 'respawn': 120, 'local': 'Snake Pit', 'nivel': 80},
    'sabuk': {'nome': 'Sabuk', 'respawn': 120, 'local': 'Sabuk', 'nivel': 90},
    'bicheon_4f': {'nome': 'Boss Bicheon 4F', 'respawn': 120, 'local': 'Vale Oculto de Bicheon 4F', 'nivel': 75},
    'snake_4f': {'nome': 'Boss Snake 4F', 'respawn': 120, 'local': 'Vale das Serpentes Oculto 4F', 'nivel': 75},
    'lunula_4f': {'nome': 'Boss Lúnula 4F', 'respawn': 120, 'local': 'Vale Oculto de Lúnula de Sangue 4F', 'nivel': 75},
}

# Bosses com horários fixos
BOSS_FIXED_SCHEDULES = {
    # World Boss - Nerkan (Terça 19:00 server time, atacável 23:00)
    'nerkan': {
        'nome': 'Arco de Chama Negra Demônio Nerkan (World Boss)',
        'horarios': ['19:00'],
        'dia_semana': 1,  # 0=Seg, 1=Ter, 2=Qua, 3=Qui, 4=Sex, 5=Sáb, 6=Dom
        'local': 'Black Flame Abaddon (portal Lúnula 4F)',
        'nivel': 100,
        'tipo': 'World Boss',
        'obs': 'Selado às 19:00, atacável às 23:00'
    },
    # Special Boss - Utukan (Sexta 22:00)
    'utukan': {
        'nome': 'Crimson Emperor Utukan (Special Boss)',
        'horarios': ['22:00'],
        'dia_semana': 4,  # Sexta
        'local': 'Crimson Abaddon (portal Snake Valley 4F)',
        'nivel': 120,
        'tipo': 'Special Boss'
    },
    # Special Boss - Krukan (Segunda 22:00)
    'krukan': {
        'nome': 'Demon Spider of Hell Krukan (Special Boss)',
        'horarios': ['22:00'],
        'dia_semana': 0,  # Segunda
        'local': 'Shackling Abaddon (portal Bicheon Valley 4F)',
        'nivel': 120,
        'tipo': 'Special Boss'
    },
    # Bosses de Campo - Exemplo (ajuste conforme necessário)
    'campo_bicheon': {
        'nome': 'Boss de Campo - Bicheon',
        'horarios': ['00:00', '03:00', '06:00', '09:00', '12:00', '15:00', '18:00', '21:00'],
        'local': 'Vale Oculto de Bicheon 4F',
        'nivel': 75,
        'tipo': 'Campo'
    },
    'campo_snake': {
        'nome': 'Boss de Campo - Snake Valley',
        'horarios': ['00:00', '03:00', '06:00', '09:00', '12:00', '15:00', '18:00', '21:00'],
        'local': 'Vale das Serpentes Oculto 4F',
        'nivel': 75,
        'tipo': 'Campo'
    },
    'campo_lunula': {
        'nome': 'Boss de Campo - Lúnula',
        'horarios': ['00:00', '03:00', '06:00', '09:00', '12:00', '15:00', '18:00', '21:00'],
        'local': 'Vale Oculto de Lúnula de Sangue 4F',
        'nivel': 75,
        'tipo': 'Campo'
    },
}

# ======== FUNÇÕES AUXILIARES ========

def load_boss_data():
    if os.path.exists(BOSS_DATA_FILE):
        with open(BOSS_DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_boss_data(data):
    with open(BOSS_DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

boss_data = load_boss_data()

def get_next_spawn_time(boss_info):
    """Calcula o próximo horário de spawn (usa fuso do servidor)"""
    now = datetime.now(SERVER_TZ)

    # Boss semanal (dia específico)
    if 'dia_semana' in boss_info:
        target_day = boss_info['dia_semana']
        days_ahead = target_day - now.weekday()
        if days_ahead < 0:
            days_ahead += 7
        elif days_ahead == 0:
            h, m = map(int, boss_info['horarios'][0].split(':'))
            candidate = now.replace(hour=h, minute=m, second=0, microsecond=0)
            if candidate > now:
                return candidate
            days_ahead = 7
        next_date = now + timedelta(days=days_ahead)
        h, m = map(int, boss_info['horarios'][0].split(':'))
        return next_date.replace(hour=h, minute=m, second=0, microsecond=0)

    # Boss com múltiplos horários diários
    candidates = []
    for time_str in boss_info['horarios']:
        h, m = map(int, time_str.split(':'))
        spawn_time = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if spawn_time > now:
            candidates.append(spawn_time)

    if candidates:
        return min(candidates)

    # Próximo horário é amanhã
    tomorrow = now + timedelta(days=1)
    h, m = map(int, boss_info['horarios'][0].split(':'))
    return tomorrow.replace(hour=h, minute=m, second=0, microsecond=0)

# ======== COMANDOS - BOSSES DINÂMICOS ========

@bot.command(name='boss')
async def register_boss(ctx, boss_name: str):
    """Registra quando um boss morreu. Ex: !boss praça_6f"""
    boss_name = boss_name.lower()

    if boss_name not in BOSS_RESPAWN_TIMES:
        await ctx.send(f"❌ Boss `{boss_name}` não encontrado. Use `!bosses` para ver a lista.")
        return

    boss_info = BOSS_RESPAWN_TIMES[boss_name]
    death_time = datetime.now(SERVER_TZ)
    respawn_time = death_time + timedelta(minutes=boss_info['respawn'])

    boss_data[boss_name] = {
        'morte': death_time.isoformat(),
        'respawn': respawn_time.isoformat(),
        'local': boss_info['local'],
        'nivel': boss_info['nivel']
    }
    save_boss_data(boss_data)

    respawn_local = respawn_time.astimezone(LOCAL_TZ)

    embed = discord.Embed(
        title="✅ Boss Registrado - SA12",
        description=f"**{boss_info['nome']}** morreu!",
        color=discord.Color.green()
    )
    embed.add_field(name="📍 Local", value=boss_info['local'], inline=True)
    embed.add_field(name="⚔️ Nível", value=boss_info['nivel'], inline=True)
    embed.add_field(name="⏰ Respawn", 
                    value=f"{respawn_time.strftime('%H:%M')} (server)\n{respawn_local.strftime('%H:%M')} (Irlanda)", 
                    inline=False)

    await ctx.send(embed=embed)

@bot.command(name='lista')
async def list_bosses(ctx):
    """Lista todos os bosses rastreados (SA12)"""
    if not boss_data:
        await ctx.send("📭 Nenhum boss sendo rastreado no momento.")
        return

    now = datetime.now(SERVER_TZ)
    now_local = now.astimezone(LOCAL_TZ)

    embed = discord.Embed(
        title="📋 Bosses Rastreados - SA12",
        color=discord.Color.blue(),
        timestamp=now_local
    )

    for boss_key, data in boss_data.items():
        if boss_key in BOSS_RESPAWN_TIMES:
            boss_info = BOSS_RESPAWN_TIMES[boss_key]
            respawn_time = datetime.fromisoformat(data['respawn']).astimezone(SERVER_TZ)
            respawn_local = respawn_time.astimezone(LOCAL_TZ)

            time_left = respawn_time - now
            if time_left.total_seconds() > 0:
                hours, remainder = divmod(int(time_left.total_seconds()), 3600)
                minutes, _ = divmod(remainder, 60)
                status = f"⏳ Respawn em {hours}h {minutes}m"
            else:
                status = "✅ Disponível agora!"

            embed.add_field(
                name=f"{boss_info['nome']} (Lv.{data['nivel']})",
                value=f"📍 {data['local']}\n{status}\n🕒 {respawn_time.strftime('%H:%M')} server | {respawn_local.strftime('%H:%M')} Irlanda",
                inline=False
            )

    await ctx.send(embed=embed)

@bot.command(name='limpar')
async def clear_boss(ctx, boss_name: str):
    """Remove um boss da lista. Ex: !limpar praça_6f"""
    boss_name = boss_name.lower()

    if boss_name in boss_data:
        del boss_data[boss_name]
        save_boss_data(boss_data)
        await ctx.send(f"✅ Boss `{boss_name}` removido da lista.")
    else:
        await ctx.send(f"❌ Boss `{boss_name}` não está sendo rastreado.")

@bot.command(name='bosses')
async def list_available_bosses(ctx):
    """Lista todos os bosses disponíveis para rastreamento"""
    embed = discord.Embed(
        title="🎯 Bosses Disponíveis - SA12",
        description="Use `!boss <nome>` para registrar quando um boss morrer",
        color=discord.Color.purple()
    )

    for key, info in BOSS_RESPAWN_TIMES.items():
        embed.add_field(
            name=f"`{key}`",
            value=f"{info['nome']}\n📍 {info['local']}\n⚔️ Lv.{info['nivel']}\n⏱️ Respawn: {info['respawn']}min",
            inline=True
        )

    await ctx.send(embed=embed)

# ======== COMANDOS - BOSSES FIXOS ========

@bot.command(name='horarios')
async def show_schedules(ctx, filtro: str = None):
    """Mostra horários fixos de bosses. Ex: !horarios campo"""
    now_server = datetime.now(SERVER_TZ)
    now_local = now_server.astimezone(LOCAL_TZ)

    embed = discord.Embed(
        title="🗓️ Horários de Boss - SA12",
        description=f"🕒 Server: {now_server.strftime('%d/%m %H:%M')} | 🇮🇪 Irlanda: {now_local.strftime('%d/%m %H:%M')}",
        color=discord.Color.gold(),
        timestamp=now_local
    )

    # Agrupar por tipo
    tipos = {}
    for key, info in BOSS_FIXED_SCHEDULES.items():
        tipo = info.get('tipo', 'Outros')
        if filtro and filtro.lower() not in tipo.lower():
            continue
        tipos.setdefault(tipo, []).append(info)

    for tipo, bosses in tipos.items():
        txt = ""
        for info in bosses:
            next_spawn_server = get_next_spawn_time(info)
            next_spawn_local = next_spawn_server.astimezone(LOCAL_TZ)
            delta = next_spawn_server - now_server
            h, r = divmod(int(delta.total_seconds()), 3600)
            m, _ = divmod(r, 60)

            txt += f"**{info['nome']}** (Lv.{info['nivel']})\n"
            txt += f"📍 {info['local']}\n"

            if 'dia_semana' in info:
                dias = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']
                txt += f"🗓️ Toda {dias[info['dia_semana']]} às {', '.join(info['horarios'])} (server)\n"
            else:
                txt += f"🕒 Horários (server): {', '.join(info['horarios'])}\n"

            if 'obs' in info:
                txt += f"ℹ️ {info['obs']}\n"

            txt += f"⏰ Próximo: {next_spawn_server.strftime('%d/%m %H:%M')} server | {next_spawn_local.strftime('%H:%M')} Irlanda (em {h}h {m}m)\n\n"

        if txt:
            embed.add_field(name=f"🎯 {tipo}", value=txt, inline=False)

    if not tipos:
        embed.description = "❌ Nenhum boss encontrado com esse filtro."

    await ctx.send(embed=embed)

@bot.command(name='proximo')
async def upcoming_bosses(ctx, horas: int = 3):
    """Mostra bosses que spawnam nas próximas X horas. Ex: !proximo 6"""
    now_server = datetime.now(SERVER_TZ)
    now_local = now_server.astimezone(LOCAL_TZ)

    upcoming = []

    # Bosses fixos
    for info in BOSS_FIXED_SCHEDULES.values():
        next_spawn = get_next_spawn_time(info)
        delta = (next_spawn - now_server).total_seconds()
        if 0 < delta <= horas * 3600:
            upcoming.append((info['nome'], next_spawn, info['local'], 'fixo'))

    # Bosses dinâmicos
    for boss_key, data in boss_data.items():
        if boss_key in BOSS_RESPAWN_TIMES:
            respawn_time = datetime.fromisoformat(data['respawn']).astimezone(SERVER_TZ)
            delta = (respawn_time - now_server).total_seconds()
            if 0 < delta <= horas * 3600:
                boss_info = BOSS_RESPAWN_TIMES[boss_key]
                upcoming.append((boss_info['nome'], respawn_time, data['local'], 'dinâmico'))

    upcoming.sort(key=lambda x: x[1])

    if not upcoming:
        await ctx.send(f"📭 Nenhum boss spawna nas próximas {horas} horas no SA12.")
        return

    embed = discord.Embed(
        title=f"⏰ Próximos Spawns - SA12 ({horas}h)",
        color=discord.Color.orange(),
        timestamp=now_local
    )

    desc = ""
    for nome, spawn_time, local, tipo in upcoming:
        spawn_local = spawn_time.astimezone(LOCAL_TZ)
        delta = spawn_time - now_server
        h, r = divmod(int(delta.total_seconds()), 3600)
        m, _ = divmod(r, 60)

        emoji = "📌" if tipo == 'fixo' else "⚔️"
        desc += f"{emoji} **{nome}**\n"
        desc += f"   📍 {local}\n"
        desc += f"   🕒 {spawn_time.strftime('%H:%M')} server | {spawn_local.strftime('%H:%M')} Irlanda (em {h}h {m}m)\n\n"

    embed.description = desc
    await ctx.send(embed=embed)

@bot.command(name='hoje')
async def today_schedule(ctx):
    """Mostra todos os bosses de hoje"""
    await show_schedules(ctx)

# ======== SISTEMA DE NOTIFICAÇÕES ========

@tasks.loop(minutes=1)
async def check_boss_alerts():
    """Verifica e envia alertas de bosses"""
    now = datetime.now(SERVER_TZ)

    for guild in bot.guilds:
        channel = discord.utils.get(guild.text_channels, name=ALERT_CHANNEL_NAME)
        if not channel:
            continue

        # Alertas de bosses dinâmicos (10 min antes)
        for boss_key, data in list(boss_data.items()):
            if boss_key in BOSS_RESPAWN_TIMES:
                respawn_time = datetime.fromisoformat(data['respawn']).astimezone(SERVER_TZ)
                time_until = (respawn_time - now).total_seconds()

                if 590 <= time_until <= 610:  # ~10 minutos
                    boss_info = BOSS_RESPAWN_TIMES[boss_key]
                    respawn_local = respawn_time.astimezone(LOCAL_TZ)

                    embed = discord.Embed(
                        title="⚠️ ALERTA DE BOSS - SA12",
                        description=f"**{boss_info['nome']}** respawna em ~10 minutos!",
                        color=discord.Color.red()
                    )
                    embed.add_field(name="📍 Local", value=data['local'], inline=True)
                    embed.add_field(name="⚔️ Nível", value=data['nivel'], inline=True)
                    embed.add_field(name="⏰ Horário", 
                                    value=f"{respawn_time.strftime('%H:%M')} server\n{respawn_local.strftime('%H:%M')} Irlanda", 
                                    inline=False)

                    await channel.send("@here", embed=embed)

        # Alertas de bosses fixos (15 min antes)
        for info in BOSS_FIXED_SCHEDULES.values():
            next_spawn = get_next_spawn_time(info)
            time_until = (next_spawn - now).total_seconds()

            if 890 <= time_until <= 910:  # ~15 minutos
                spawn_local = next_spawn.astimezone(LOCAL_TZ)

                embed = discord.Embed(
                    title="🔔 ALERTA DE BOSS FIXO - SA12",
                    description=f"**{info['nome']}** spawna em ~15 minutos!",
                    color=discord.Color.orange()
                )
                embed.add_field(name="📍 Local", value=info['local'], inline=True)
                embed.add_field(name="⚔️ Nível", value=info['nivel'], inline=True)
                embed.add_field(name="⏰ Horário", 
                                value=f"{next_spawn.strftime('%H:%M')} server\n{spawn_local.strftime('%H:%M')} Irlanda", 
                                inline=False)

                if 'obs' in info:
                    embed.add_field(name="ℹ️ Observação", value=info['obs'], inline=False)

                await channel.send("@here", embed=embed)

@check_boss_alerts.before_loop
async def before_alerts():
    await bot.wait_until_ready()

# ======== COMANDO DE AJUDA ========

@bot.command(name='ajuda')
async def help_command(ctx):
    """Mostra todos os comandos disponíveis"""
    embed = discord.Embed(
        title="📖 Comandos do Bot - SA12",
        description="Bot de rastreamento de bosses do MIR4 - Servidor SA12",
        color=discord.Color.blue()
    )

    embed.add_field(
        name="⚔️ Bosses Dinâmicos",
        value=(
            "`!boss <nome>` - Registra morte de um boss\n"
            "`!lista` - Lista bosses rastreados\n"
            "`!limpar <nome>` - Remove boss da lista\n"
            "`!bosses` - Lista bosses disponíveis"
        ),
        inline=False
    )

    embed.add_field(
        name="🗓️ Horários Fixos",
        value=(
            "`!horarios [filtro]` - Mostra horários fixos\n"
            "`!proximo [horas]` - Próximos spawns\n"
            "`!hoje` - Agenda de hoje"
        ),
        inline=False
    )

    embed.add_field(
        name="ℹ️ Informações",
        value=(
            "• Horários mostrados em **Server Time** e **Irlanda**\n"
            "• Alertas automáticos no canal `#boss-alerts`\n"
            "• Bosses dinâmicos: alerta 10min antes\n"
            "• Bosses fixos: alerta 15min antes"
        ),
        inline=False
    )

    embed.set_footer(text="Bot criado para o servidor SA12 do MIR4")

    await ctx.send(embed=embed)

# ======== EVENTOS ========

@bot.event
async def on_ready():
    print(f'✅ {bot.user} está online!')
    print(f'📡 Conectado em {len(bot.guilds)} servidor(es)')
    print(f'🌍 Fuso do servidor: {SERVER_TZ}')
    print(f'🇮🇪 Fuso local (Irlanda): {LOCAL_TZ}')
    check_boss_alerts.start()

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ Argumento faltando. Use `!ajuda` para ver os comandos.")
    elif isinstance(error, commands.CommandNotFound):
        pass  # Ignora comandos não encontrados
    else:
        print(f"Erro: {error}")

# ======== INICIAR BOT ========

if __name__ == '__main__':
    TOKEN = os.getenv('DISCORD_TOKEN')
    if not TOKEN:
        print("❌ ERRO: Token do Discord não encontrado!")
        print("Configure a variável de ambiente DISCORD_TOKEN")
    else:
        bot.run(TOKEN)
