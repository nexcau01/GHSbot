
import os
import io
import html
import random
import sqlite3

import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime, timezone, date, timedelta
from dotenv import load_dotenv


# =====================================================
# CONFIGURAÇÕES
# =====================================================

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")

GUILD_ID = 1574229507404075209

SERVER_CONFIG = {
    GUILD_ID: {
        "name": "GHS",
        "category_id": 1574229508033085524,
        "staff_role_id": 1574239317403111624,
        "log_channel_id": 1575529472877273128
    }
}

WELCOME_CHANNEL = 1574229508033085525
LEAVE_CHANNEL = 1575502677113049088
BAN_CHANNEL = 1575502710378336336

SUGGESTION_CHANNEL = None

WORK_COOLDOWN = 30 * 60

intents = discord.Intents.all()


# =====================================================
# LOJA DE CARGOS
# =====================================================

ROLE_SHOP = {
    1: {
        "name": "👑 Vip+",
        "role_id": 1575563835472085093,
        "price": 5000,
        "discount": 5,
        "exclusive": True
    },
    2: {
        "name": "💷 MVip",
        "role_id": 1575564049020752033,
        "price": 10000,
        "discount": 10,
        "exclusive": True
    },
    3: {
        "name": "🥈 Elite",
        "role_id": 1575564390512459797,
        "price": 15000,
        "discount": 15,
        "exclusive": True
    },
    4: {
        "name": "💎 Lendário",
        "role_id": 1575564545974477004,
        "price": 25000,
        "discount": 20,
        "exclusive": True
    },
    5: {
        "name": "🌟 VIP Customer",
        "role_id": 1574242495888363560,
        "price": 3000,
        "discount": 5,
        "exclusive": False
    },
    6: {
        "name": "💎 Customer",
        "role_id": 1574239458742509660,
        "price": 1500,
        "discount": 0,
        "exclusive": False
    }
}

VIP_ROLE_IDS = {
    item["role_id"]
    for item in ROLE_SHOP.values()
    if item["exclusive"]
}


# =====================================================
# LOJA DE ITENS
# =====================================================

SHOP_ITEMS = {
    1: {
        "name": "📦 Caixa Misteriosa",
        "price": 500,
        "description": "Um item misterioso para sua coleção."
    },
    2: {
        "name": "🍀 Cartão da Sorte",
        "price": 750,
        "description": "Um cartão especial de colecionador."
    },
    3: {
        "name": "💠 Cristal GHS",
        "price": 1200,
        "description": "Um cristal raro do universo GHS."
    },
    4: {
        "name": "🏆 Relíquia Dourada",
        "price": 2500,
        "description": "Uma relíquia exclusiva para colecionadores."
    }
}


# =====================================================
# BANCO DE DADOS
# =====================================================

db = sqlite3.connect("ghs.db")
cursor = db.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    moderator_id INTEGER,
    reason TEXT,
    date TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS economy (
    user_id INTEGER PRIMARY KEY,
    balance INTEGER DEFAULT 0,
    last_daily TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS levels (
    user_id INTEGER PRIMARY KEY,
    xp INTEGER DEFAULT 0,
    level INTEGER DEFAULT 0
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS inventory (
    user_id INTEGER,
    item_id INTEGER,
    quantity INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, item_id)
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS work_stats (
    user_id INTEGER PRIMARY KEY,
    xp INTEGER DEFAULT 0,
    level INTEGER DEFAULT 0,
    last_work TEXT
)
""")

db.commit()


# =====================================================
# BOT PRINCIPAL
# =====================================================

class GHSBot(commands.Bot):

    async def setup_hook(self):
        guild = discord.Object(id=GUILD_ID)

        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

        self.add_view(TicketPanelView())
        self.add_view(TicketControlsView())

        print("Comandos sincronizados!")
        print("Views persistentes carregadas!")


bot = GHSBot(
    command_prefix="!",
    intents=intents
)


# =====================================================
# FUNÇÕES AUXILIARES
# =====================================================

xp_cooldown = {}


def get_config(guild):
    if guild is None:
        return None

    return SERVER_CONFIG.get(guild.id)


def get_data(channel):
    if not channel.topic:
        return {}

    return dict(
        item.split("=", 1)
        for item in channel.topic.split(";")
        if "=" in item
    )


def save_data(data):
    return ";".join(
        f"{key}={value}"
        for key, value in data.items()
    )


def is_staff(member, config):
    if member.guild_permissions.administrator:
        return True

    role_id = config["staff_role_id"]

    if role_id is None:
        return member.guild_permissions.manage_channels

    return any(
        role.id == role_id
        for role in member.roles
    )


async def send_log(guild, embed, file=None):
    config = get_config(guild)

    if not config:
        return

    channel = guild.get_channel(config["log_channel_id"])

    if isinstance(channel, discord.TextChannel):
        await channel.send(embed=embed, file=file)


async def send_to_channel(channel_id, message):
    channel = bot.get_channel(channel_id)

    if channel:
        await channel.send(message)


def get_balance(user_id):
    cursor.execute(
        "INSERT OR IGNORE INTO economy (user_id) VALUES (?)",
        (user_id,)
    )

    cursor.execute(
        "SELECT balance FROM economy WHERE user_id = ?",
        (user_id,)
    )

    db.commit()
    return cursor.fetchone()[0]


def add_coins(user_id, amount):
    cursor.execute(
        "INSERT OR IGNORE INTO economy (user_id) VALUES (?)",
        (user_id,)
    )

    cursor.execute(
        "UPDATE economy SET balance = balance + ? WHERE user_id = ?",
        (amount, user_id)
    )

    db.commit()


def get_work_data(user_id):
    cursor.execute(
        "INSERT OR IGNORE INTO work_stats (user_id) VALUES (?)",
        (user_id,)
    )

    cursor.execute(
        "SELECT xp, level, last_work FROM work_stats WHERE user_id = ?",
        (user_id,)
    )

    db.commit()
    return cursor.fetchone()


def get_member_discount(member):
    discounts = []

    for item in ROLE_SHOP.values():
        role = member.guild.get_role(item["role_id"])

        if role and role in member.roles:
            discounts.append(item["discount"])

    return max(discounts, default=0)


# =====================================================
# EVENTOS
# =====================================================

@bot.event
async def on_ready():
    print("=" * 40)
    print(f"GHS ONLINE: {bot.user}")
    print(f"ID: {bot.user.id}")
    print("=" * 40)


@bot.event
async def on_member_join(member):
    if member.guild.id != GUILD_ID:
        return

    await send_to_channel(
        WELCOME_CHANNEL,
        f"Bem-vindo {member.mention} ao **GHS**! "
        "Leia as regras e aproveite o servidor!"
    )


@bot.event
async def on_member_remove(member):
    if member.guild.id != GUILD_ID:
        return

    await send_to_channel(
        LEAVE_CHANNEL,
        f"👋 {member.mention} saiu do GHS."
    )


@bot.event
async def on_member_ban(guild, user):
    if guild.id != GUILD_ID:
        return

    await send_to_channel(
        BAN_CHANNEL,
        f"🔨 {user} foi banido do servidor."
    )


@bot.event
async def on_member_unban(guild, user):
    if guild.id != GUILD_ID:
        return

    await send_to_channel(
        BAN_CHANNEL,
        f"♻️ {user} foi desbanido."
    )


@bot.event
async def on_message(message):
    if message.author.bot:
        return

    if message.guild and message.guild.id == GUILD_ID:
        user_id = message.author.id
        now = datetime.now(timezone.utc).timestamp()

        if now - xp_cooldown.get(user_id, 0) >= 60:
            xp_cooldown[user_id] = now

            cursor.execute(
                "INSERT OR IGNORE INTO levels (user_id) VALUES (?)",
                (user_id,)
            )

            cursor.execute(
                "UPDATE levels SET xp = xp + ? WHERE user_id = ?",
                (random.randint(10, 20), user_id)
            )

            cursor.execute(
                "SELECT xp, level FROM levels WHERE user_id = ?",
                (user_id,)
            )

            xp, level = cursor.fetchone()

            required = (level + 1) * 100

            while xp >= required:
                xp -= required
                level += 1
                required = (level + 1) * 100

                await message.channel.send(
                    f"🎉 {message.author.mention}, você alcançou o nível {level}!"
                )

            cursor.execute(
                "UPDATE levels SET xp = ?, level = ? WHERE user_id = ?",
                (xp, level, user_id)
            )

            db.commit()

    await bot.process_commands(message)


# =====================================================
# TRANSCRIÇÃO DOS TICKETS
# =====================================================

async def generate_transcript(channel):
    messages = []

    async for message in channel.history(
        limit=None,
        oldest_first=True
    ):
        content = html.escape(message.content or "")
        attachments = ""

        for attachment in message.attachments:
            url = html.escape(attachment.url, quote=True)
            filename = html.escape(attachment.filename)

            attachments += (
                f'<p><a href="{url}">{filename}</a></p>'
            )

        messages.append(f"""
        <div class="message">
            <strong>{html.escape(str(message.author))}</strong>
            <small>{message.created_at.strftime('%d/%m/%Y %H:%M')}</small>
            <p>{content}</p>
            {attachments}
        </div>
        """)

    document = f"""
    <!DOCTYPE html>
    <html lang="pt-br">
    <head>
        <meta charset="UTF-8">
        <title>GHS Ticket Transcript</title>
        <style>
            body {{
                background: #171923;
                color: white;
                font-family: Arial;
                padding: 30px;
            }}
            .message {{
                background: #252938;
                padding: 15px;
                margin: 12px 0;
                border-radius: 8px;
            }}
        </style>
    </head>
    <body>
        <h1>GHS | Ticket Transcript</h1>
        <p>Servidor: {html.escape(channel.guild.name)}</p>
        <p>Canal: {html.escape(channel.name)}</p>
        {''.join(messages)}
    </body>
    </html>
    """

    return discord.File(
        io.BytesIO(document.encode("utf-8")),
        filename=f"{channel.name}-transcript.html"
    )


# =====================================================
# SISTEMA DE TICKETS
# =====================================================

class TicketModal(discord.ui.Modal, title="Abrir atendimento"):

    subject = discord.ui.TextInput(
        label="Assunto",
        max_length=100
    )

    description = discord.ui.TextInput(
        label="Descreva seu problema",
        style=discord.TextStyle.paragraph,
        max_length=1000
    )

    def __init__(self, ticket_type):
        super().__init__()
        self.ticket_type = ticket_type

    async def on_submit(self, interaction):
        guild = interaction.guild
        user = interaction.user
        config = get_config(guild)

        if not config:
            return await interaction.response.send_message(
                "Servidor não configurado.",
                ephemeral=True
            )

        existing = discord.utils.find(
            lambda channel:
                get_data(channel).get("owner") == str(user.id)
                and get_data(channel).get("status") == "open",
            guild.text_channels
        )

        if existing:
            return await interaction.response.send_message(
                f"Você já tem um ticket: {existing.mention}",
                ephemeral=True
            )

        await interaction.response.defer(ephemeral=True)

        category = guild.get_channel(config["category_id"])
        staff_role = guild.get_role(config["staff_role_id"])

        bot_member = guild.me or guild.get_member(bot.user.id)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False
            ),
            user: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True
            )
        }

        if bot_member:
            overwrites[bot_member] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                manage_channels=True
            )

        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                manage_messages=True
            )

        data = {
            "owner": str(user.id),
            "status": "open",
            "type": self.ticket_type,
            "priority": "normal"
        }

        channel = await guild.create_text_channel(
            name=f"ticket-{user.name}"[:90],
            category=category if isinstance(
                category, discord.CategoryChannel) else None,
            overwrites=overwrites,
            topic=save_data(data)
        )

        embed = discord.Embed(
            title="🎫 Novo atendimento",
            description=(
                f"Cliente: {user.mention}\n"
                f"Tipo: **{self.ticket_type}**\n"
                f"Assunto: **{self.subject.value}**\n\n"
                f"{self.description.value}"
            ),
            color=discord.Color.blurple()
        )

        await channel.send(
            content=staff_role.mention if staff_role else user.mention,
            embed=embed,
            view=TicketControlsView()
        )

        await send_log(
            guild,
            discord.Embed(
                title="📥 Novo ticket",
                description=f"{user.mention} abriu {channel.mention}",
                color=discord.Color.green()
            )
        )

        await interaction.followup.send(
            f"Ticket criado: {channel.mention}",
            ephemeral=True
        )


class TicketPanelView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.select(
        placeholder="Selecione o atendimento",
        custom_id="ticket:category",
        options=[
            discord.SelectOption(label="Suporte técnico", emoji="🛠️"),
            discord.SelectOption(label="Compras", emoji="🛒"),
            discord.SelectOption(label="Parcerias", emoji="🤝"),
            discord.SelectOption(label="Outros assuntos", emoji="💬")
        ]
    )
    async def select_category(self, interaction, select):
        if interaction.guild_id != GUILD_ID:
            return await interaction.response.send_message(
                "Servidor não configurado.",
                ephemeral=True
            )

        await interaction.response.send_modal(
            TicketModal(select.values[0])
        )


class TicketControlsView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Marcar prioridade",
        emoji="🚨",
        style=discord.ButtonStyle.primary,
        custom_id="ticket:priority"
    )
    async def priority(self, interaction, button):
        channel = interaction.channel
        config = get_config(interaction.guild)

        if not isinstance(channel, discord.TextChannel):
            return

        data = get_data(channel)

        if not config or data.get("status") != "open":
            return await interaction.response.send_message(
                "Ticket inválido.",
                ephemeral=True
            )

        if not is_staff(interaction.user, config):
            return await interaction.response.send_message(
                "Somente a equipe pode fazer isso.",
                ephemeral=True
            )

        if data.get("priority") == "high":
            return await interaction.response.send_message(
                "Já está prioritário.",
                ephemeral=True
            )

        data["priority"] = "high"

        await channel.edit(
            name=f"priority-{channel.name}"[:100],
            topic=save_data(data)
        )

        await interaction.response.send_message(
            "🚨 Prioridade marcada!",
            ephemeral=True
        )

    @discord.ui.button(
        label="Fechar ticket",
        emoji="🔒",
        style=discord.ButtonStyle.danger,
        custom_id="ticket:close"
    )
    async def close(self, interaction, button):
        channel = interaction.channel
        guild = interaction.guild
        config = get_config(guild)

        if not isinstance(channel, discord.TextChannel):
            return

        data = get_data(channel)

        if not config or data.get("status") != "open":
            return await interaction.response.send_message(
                "Ticket inválido ou fechado.",
                ephemeral=True
            )

        owner_id = int(data["owner"])

        if (
            interaction.user.id != owner_id
            and not is_staff(interaction.user, config)
        ):
            return await interaction.response.send_message(
                "Você não pode fechar este ticket.",
                ephemeral=True
            )

        await interaction.response.defer(ephemeral=True)

        transcript = await generate_transcript(channel)

        owner = guild.get_member(owner_id)

        if owner:
            await channel.set_permissions(
                owner,
                view_channel=True,
                send_messages=False
            )

        data["status"] = "closed"

        await channel.edit(
            name=f"closed-{channel.name}"[:100],
            topic=save_data(data)
        )

        await channel.send(
            embed=discord.Embed(
                title="🔒 Atendimento encerrado",
                description=f"Fechado por {interaction.user.mention}.",
                color=discord.Color.red()
            )
        )

        await send_log(
            guild,
            discord.Embed(
                title="📁 Ticket encerrado",
                description=(
                    f"Cliente: <@{owner_id}>\n"
                    f"Canal: {channel.mention}\n"
                    f"Fechado por: {interaction.user.mention}"
                ),
                color=discord.Color.red()
            ),
            transcript
        )

        await interaction.followup.send(
            "Ticket fechado e transcrição registrada!",
            ephemeral=True
        )


# =====================================================
# COMANDOS DE TICKETS
# =====================================================

@bot.tree.command(
    name="setup",
    description="Publicar o painel de atendimento"
)
@app_commands.checks.has_permissions(manage_guild=True)
async def setup(interaction):
    if interaction.guild_id != GUILD_ID:
        return await interaction.response.send_message(
            "Servidor não configurado.",
            ephemeral=True
        )

    embed = discord.Embed(
        title="🎫 GHS | Central de Atendimento",
        description=(
            "Precisa de ajuda? Nossa equipe está pronta!\n\n"
            "1. Selecione o tipo de atendimento.\n"
            "2. Preencha o formulário.\n"
            "3. Aguarde nossa equipe."
        ),
        color=discord.Color.blurple()
    )

    await interaction.response.send_message(
        embed=embed,
        view=TicketPanelView()
    )


@bot.tree.command(
    name="ticketadmin",
    description="Consultar tickets abertos"
)
@app_commands.checks.has_permissions(manage_guild=True)
async def ticketadmin(interaction):
    tickets = [
        channel for channel in interaction.guild.text_channels
        if get_data(channel).get("status") == "open"
    ]

    embed = discord.Embed(
        title="⚙️ GHS | Administração",
        description=f"Tickets abertos: **{len(tickets)}**",
        color=discord.Color.blurple()
    )

    for channel in tickets[:20]:
        data = get_data(channel)

        embed.add_field(
            name=channel.name,
            value=(
                f"Cliente: <@{data.get('owner')}>\n"
                f"Tipo: {data.get('type')}\n"
                f"Prioridade: {data.get('priority')}"
            ),
            inline=False
        )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# =====================================================
# MODERAÇÃO
# =====================================================

@bot.command()
@commands.has_permissions(ban_members=True)
async def ban(ctx, member: discord.Member, *, reason="Sem motivo informado"):
    await member.ban(reason=reason)

    await ctx.send(f"🔨 {member} foi banido. Motivo: {reason}")

    await send_log(
        ctx.guild,
        discord.Embed(
            title="🔨 Banimento",
            description=f"Usuário: {member}\nModerador: {ctx.author}\nMotivo: {reason}",
            color=discord.Color.red()
        )
    )


@bot.command()
@commands.has_permissions(kick_members=True)
async def kick(ctx, member: discord.Member, *, reason="Sem motivo informado"):
    await member.kick(reason=reason)
    await ctx.send(f"👢 {member} foi expulso. Motivo: {reason}")


@bot.command()
@commands.has_permissions(moderate_members=True)
async def timeout(ctx, member: discord.Member, minutes: int, *, reason="Sem motivo informado"):
    if minutes <= 0:
        return await ctx.send("Informe um tempo válido.")

    await member.timeout(
        timedelta(minutes=minutes),
        reason=reason
    )

    await ctx.send(
        f"⏳ {member.mention} recebeu timeout por {minutes} minutos."
    )


@bot.command()
@commands.has_permissions(moderate_members=True)
async def warn(ctx, member: discord.Member, *, reason="Sem motivo informado"):
    cursor.execute(
        "INSERT INTO warnings (user_id, moderator_id, reason, date) VALUES (?, ?, ?, ?)",
        (
            member.id,
            ctx.author.id,
            reason,
            datetime.now(timezone.utc).isoformat()
        )
    )

    db.commit()

    await ctx.send(
        f"⚠️ {member.mention} recebeu um aviso.\nMotivo: {reason}"
    )


@bot.command()
@commands.has_permissions(moderate_members=True)
async def warnings(ctx, member: discord.Member):
    cursor.execute(
        "SELECT reason, moderator_id, date FROM warnings WHERE user_id = ?",
        (member.id,)
    )

    results = cursor.fetchall()

    embed = discord.Embed(
        title=f"⚠️ Avisos de {member}",
        color=discord.Color.orange()
    )

    if not results:
        embed.description = "Este usuário não possui avisos."
    else:
        for reason, moderator, created in results[-10:]:
            embed.add_field(
                name=f"Moderador: {moderator}",
                value=f"{reason}\n{created[:10]}",
                inline=False
            )

    await ctx.send(embed=embed)


@bot.command()
@commands.has_permissions(manage_messages=True)
async def clear(ctx, amount: int):
    if amount < 1 or amount > 100:
        return await ctx.send("Escolha um valor entre 1 e 100.")

    deleted = await ctx.channel.purge(limit=amount + 1)

    await ctx.send(
        f"🧹 {len(deleted) - 1} mensagens removidas.",
        delete_after=5
    )


# =====================================================
# ECONOMIA
# =====================================================

@bot.command(aliases=["bal"])
async def balance(ctx, member: discord.Member = None):
    member = member or ctx.author
    amount = get_balance(member.id)

    await ctx.send(
        f"💰 **Carteira de {member.display_name}:** {amount:,} moedas"
    )


@bot.command()
async def daily(ctx):
    user_id = ctx.author.id

    cursor.execute(
        "INSERT OR IGNORE INTO economy (user_id) VALUES (?)",
        (user_id,)
    )

    cursor.execute(
        "SELECT last_daily FROM economy WHERE user_id = ?",
        (user_id,)
    )

    last_daily = cursor.fetchone()[0]
    today = date.today().isoformat()

    if last_daily == today:
        return await ctx.send("Você já resgatou seu daily hoje!")

    reward = 250

    cursor.execute(
        "UPDATE economy SET balance = balance + ?, last_daily = ? WHERE user_id = ?",
        (reward, today, user_id)
    )

    db.commit()

    await ctx.send(f"🎁 Você recebeu **{reward} moedas**!")


@bot.command()
async def pay(ctx, member: discord.Member, amount: int):
    if member.bot:
        return await ctx.send("Você não pode transferir moedas para bots.")

    if member.id == ctx.author.id:
        return await ctx.send("Você não pode transferir moedas para si mesmo.")

    if amount <= 0:
        return await ctx.send("Informe um valor positivo.")

    if get_balance(ctx.author.id) < amount:
        return await ctx.send("Você não tem moedas suficientes.")

    cursor.execute(
        "UPDATE economy SET balance = balance - ? WHERE user_id = ?",
        (amount, ctx.author.id)
    )

    add_coins(member.id, amount)
    db.commit()

    await ctx.send(
        f"💸 {ctx.author.mention} transferiu **{amount:,} moedas** para {member.mention}!"
    )


@bot.command()
async def rich(ctx):
    cursor.execute("""
        SELECT user_id, balance
        FROM economy
        ORDER BY balance DESC
        LIMIT 10
    """)

    results = cursor.fetchall()

    embed = discord.Embed(
        title="🏆 Ranking de riqueza GHS",
        color=discord.Color.gold()
    )

    if not results:
        embed.description = "Ainda não há registros."
    else:
        for position, (user_id, balance_amount) in enumerate(results, start=1):
            embed.add_field(
                name=f"{position}º lugar",
                value=f"<@{user_id}> — **{balance_amount:,} moedas**",
                inline=False
            )

    await ctx.send(embed=embed)


# =====================================================
# SISTEMA DE TRABALHO E XP PROFISSIONAL
# =====================================================

@bot.command()
async def work(ctx):
    user_id = ctx.author.id

    if ctx.guild.id != GUILD_ID:
        return

    xp, level, last_work = get_work_data(user_id)

    now = datetime.now(timezone.utc)

    if last_work:
        last_time = datetime.fromisoformat(last_work)
        elapsed = (now - last_time).total_seconds()

        if elapsed < WORK_COOLDOWN:
            remaining = int(WORK_COOLDOWN - elapsed)
            minutes, seconds = divmod(remaining, 60)

            return await ctx.send(
                f"⏳ Você precisa descansar mais **{minutes}m {seconds}s** antes de trabalhar novamente."
            )

    base_reward = random.randint(80, 150)
    reward = base_reward + (level * 10)

    earned_xp = random.randint(15, 30)

    xp += earned_xp
    old_level = level

    while xp >= (level + 1) * 100:
        xp -= (level + 1) * 100
        level += 1

    add_coins(user_id, reward)

    cursor.execute(
        """
        UPDATE work_stats
        SET xp = ?, level = ?, last_work = ?
        WHERE user_id = ?
        """,
        (
            xp,
            level,
            now.isoformat(),
            user_id
        )
    )

    db.commit()

    jobs = [
        "💻 Desenvolveu um projeto para um cliente.",
        "📦 Organizou o estoque da empresa.",
        "📊 Trabalhou em um relatório importante.",
        "🎨 Criou uma identidade visual.",
        "🛠️ Resolveu um problema técnico.",
        "📢 Ajudou na divulgação de um produto.",
        "🤝 Fechou uma parceria comercial.",
        "🧾 Organizou documentos da empresa."
    ]

    embed = discord.Embed(
        title="💼 Expediente finalizado!",
        description=random.choice(jobs),
        color=discord.Color.green()
    )

    embed.add_field(
        name="💰 Salário",
        value=f"+{reward:,} moedas",
        inline=True
    )

    embed.add_field(
        name="⭐ XP profissional",
        value=f"+{earned_xp} XP",
        inline=True
    )

    embed.add_field(
        name="📈 Nível profissional",
        value=f"{level}",
        inline=True
    )

    if level > old_level:
        embed.add_field(
            name="🎉 Promoção!",
            value=f"Você alcançou o nível profissional **{level}**!",
            inline=False
        )

    embed.set_footer(
        text="Próximo expediente disponível em 30 minutos."
    )

    await ctx.send(embed=embed)


@bot.command()
async def workrank(ctx, member: discord.Member = None):
    member = member or ctx.author

    xp, level, last_work = get_work_data(member.id)

    required = (level + 1) * 100

    embed = discord.Embed(
        title=f"💼 Carreira de {member.display_name}",
        color=discord.Color.gold()
    )

    embed.set_thumbnail(url=member.display_avatar.url)

    embed.add_field(
        name="⭐ Nível profissional",
        value=level,
        inline=True
    )

    embed.add_field(
        name="📊 XP",
        value=f"{xp}/{required}",
        inline=True
    )

    embed.add_field(
        name="💰 Salário base atual",
        value=f"{80 + level * 10} a {150 + level * 10} moedas",
        inline=False
    )

    await ctx.send(embed=embed)


@bot.command()
async def worktop(ctx):
    cursor.execute("""
        SELECT user_id, xp, level
        FROM work_stats
        ORDER BY level DESC, xp DESC
        LIMIT 10
    """)

    results = cursor.fetchall()

    embed = discord.Embed(
        title="🏆 Ranking profissional GHS",
        color=discord.Color.gold()
    )

    if not results:
        embed.description = "Ninguém começou a trabalhar ainda."
    else:
        for position, (user_id, xp, level) in enumerate(results, start=1):
            embed.add_field(
                name=f"{position}º lugar",
                value=f"<@{user_id}> — Nível **{level}** ({xp} XP)",
                inline=False
            )

    await ctx.send(embed=embed)


# =====================================================
# LOJA DE ITENS
# =====================================================

@bot.command(aliases=["loja"])
async def shop(ctx):
    embed = discord.Embed(
        title="🛒 GHS | Loja de itens",
        description="Use `!buy ID` para comprar um item.",
        color=discord.Color.blurple()
    )

    for item_id, item in SHOP_ITEMS.items():
        embed.add_field(
            name=f"{item['name']} — ID {item_id}",
            value=(
                f"{item['description']}\n"
                f"Preço: **{item['price']:,} moedas**"
            ),
            inline=False
        )

    await ctx.send(embed=embed)


@bot.command(aliases=["comprar"])
async def buy(ctx, item_id: int):
    if item_id not in SHOP_ITEMS:
        return await ctx.send("Esse item não existe na loja.")

    item = SHOP_ITEMS[item_id]
    balance_amount = get_balance(ctx.author.id)

    if balance_amount < item["price"]:
        return await ctx.send("💸 Você não tem moedas suficientes.")

    cursor.execute(
        "UPDATE economy SET balance = balance - ? WHERE user_id = ?",
        (item["price"], ctx.author.id)
    )

    cursor.execute(
        """
        INSERT INTO inventory (user_id, item_id, quantity)
        VALUES (?, ?, 1)
        ON CONFLICT(user_id, item_id)
        DO UPDATE SET quantity = quantity + 1
        """,
        (ctx.author.id, item_id)
    )

    db.commit()

    await ctx.send(
        f"🛍️ Você comprou **{item['name']}** por "
        f"**{item['price']:,} moedas**!"
    )


@bot.command(aliases=["inv", "inventario"])
async def inventory(ctx, member: discord.Member = None):
    member = member or ctx.author

    cursor.execute(
        """
        SELECT item_id, quantity
        FROM inventory
        WHERE user_id = ? AND quantity > 0
        """,
        (member.id,)
    )

    results = cursor.fetchall()

    embed = discord.Embed(
        title=f"🎒 Inventário de {member.display_name}",
        color=discord.Color.blurple()
    )

    if not results:
        embed.description = "Este usuário ainda não possui itens."
    else:
        for item_id, quantity in results:
            item = SHOP_ITEMS.get(item_id)

            if item:
                embed.add_field(
                    name=item["name"],
                    value=f"Quantidade: **{quantity}**",
                    inline=False
                )

    await ctx.send(embed=embed)


# =====================================================
# LOJA DE CARGOS VIP
# =====================================================

@bot.command()
async def roleshop(ctx):
    embed = discord.Embed(
        title="👑 GHS | Loja de cargos",
        description=(
            "Compre cargos exclusivos usando suas moedas!\n"
            "Os cargos VIP oferecem descontos especiais em bots e serviços."
        ),
        color=discord.Color.gold()
    )

    for role_id, item in ROLE_SHOP.items():
        embed.add_field(
            name=f"{item['name']} — ID {role_id}",
            value=(
                f"💰 Preço: **{item['price']:,} moedas**\n"
                f"🏷️ Desconto: **{item['discount']}%**"
            ),
            inline=False
        )

    embed.set_footer(
        text="Use !buyrole ID para comprar seu cargo."
    )

    await ctx.send(embed=embed)


@bot.command()
async def buyrole(ctx, role_id: int):
    if ctx.guild.id != GUILD_ID:
        return

    if role_id not in ROLE_SHOP:
        return await ctx.send("Esse cargo não existe na loja.")

    item = ROLE_SHOP[role_id]
    member = ctx.author
    guild = ctx.guild

    role = guild.get_role(item["role_id"])

    if role is None:
        return await ctx.send(
            f"❌ Não encontrei o cargo {item['name']} no servidor."
        )

    if role in member.roles:
        return await ctx.send("Você já possui esse cargo!")

    balance_amount = get_balance(member.id)

    if balance_amount < item["price"]:
        return await ctx.send(
            f"💸 Você precisa de **{item['price'] - balance_amount:,} moedas** a mais."
        )

    bot_member = guild.me or guild.get_member(bot.user.id)

    if not bot_member or not bot_member.guild_permissions.manage_roles:
        return await ctx.send(
            "❌ O bot precisa da permissão Gerenciar cargos."
        )

    if role >= bot_member.top_role:
        return await ctx.send(
            "❌ O cargo do bot precisa estar acima do cargo que será entregue."
        )

    roles_to_remove = []

    if item["exclusive"]:
        for other_role_id in VIP_ROLE_IDS:
            if other_role_id == role.id:
                continue

            other_role = guild.get_role(other_role_id)

            if other_role and other_role in member.roles:
                roles_to_remove.append(other_role)

    try:
        await member.add_roles(
            role,
            reason="Compra na loja de cargos GHS"
        )

        if roles_to_remove:
            await member.remove_roles(
                *roles_to_remove,
                reason="Atualização de nível VIP"
            )

    except discord.Forbidden:
        return await ctx.send(
            "❌ Não consegui entregar o cargo. Confira a hierarquia e as permissões."
        )

    except discord.HTTPException:
        return await ctx.send(
            "❌ O Discord não conseguiu processar a compra. Tente novamente."
        )

    cursor.execute(
        "UPDATE economy SET balance = balance - ? WHERE user_id = ?",
        (item["price"], member.id)
    )

    db.commit()

    removed_text = ""

    if roles_to_remove:
        removed_text = (
            "\nCargos VIP anteriores removidos: "
            + ", ".join(role.name for role in roles_to_remove)
        )

    embed = discord.Embed(
        title="👑 Compra realizada!",
        description=(
            f"{member.mention}, você adquiriu **{item['name']}**!\n\n"
            f"💰 Valor: **{item['price']:,} moedas**\n"
            f"🏷️ Desconto liberado: **{item['discount']}%**"
            f"{removed_text}"
        ),
        color=discord.Color.gold()
    )

    await ctx.send(embed=embed)


@bot.command()
async def myroles(ctx):
    member = ctx.author

    owned = []

    for item in ROLE_SHOP.values():
        role = ctx.guild.get_role(item["role_id"])

        if role and role in member.roles:
            owned.append(item)

    embed = discord.Embed(
        title=f"👑 Cargos de {member.display_name}",
        color=discord.Color.gold()
    )

    if not owned:
        embed.description = "Você ainda não possui cargos da loja."
    else:
        for item in owned:
            embed.add_field(
                name=item["name"],
                value=f"Desconto: **{item['discount']}%**",
                inline=False
            )

    await ctx.send(embed=embed)


@bot.command()
async def discount(ctx):
    member = ctx.author
    percentage = get_member_discount(member)

    embed = discord.Embed(
        title="🏷️ Seu desconto GHS",
        description=(
            f"Seu desconto atual é de **{percentage}%** "
            "em compras e serviços elegíveis."
        ),
        color=discord.Color.gold()
    )

    await ctx.send(embed=embed)


@bot.command()
@commands.has_permissions(manage_guild=True)
async def discountcheck(ctx, member: discord.Member):
    percentage = get_member_discount(member)

    await ctx.send(
        f"🏷️ {member.mention} possui **{percentage}% de desconto**."
    )


# =====================================================
# NÍVEIS POR MENSAGENS
# =====================================================

@bot.command()
async def rank(ctx, member: discord.Member = None):
    member = member or ctx.author

    cursor.execute(
        "SELECT xp, level FROM levels WHERE user_id = ?",
        (member.id,)
    )

    result = cursor.fetchone()

    if not result:
        return await ctx.send("Este usuário ainda não possui XP.")

    xp, level = result

    await ctx.send(
        f"🏆 **Rank de {member.display_name}**\n"
        f"Nível: {level}\n"
        f"XP: {xp}/{(level + 1) * 100}"
    )


# =====================================================
# SUGESTÕES
# =====================================================

@bot.command()
async def suggest(ctx, *, suggestion):
    if SUGGESTION_CHANNEL is None:
        return await ctx.send("Canal de sugestões ainda não configurado.")

    channel = bot.get_channel(SUGGESTION_CHANNEL)

    if not channel:
        return await ctx.send("Canal de sugestões não encontrado.")

    embed = discord.Embed(
        title="💡 Nova sugestão",
        description=suggestion,
        color=discord.Color.gold()
    )

    embed.set_author(
        name=ctx.author.display_name,
        icon_url=ctx.author.display_avatar.url
    )

    message = await channel.send(embed=embed)

    await message.add_reaction("👍")
    await message.add_reaction("👎")

    await ctx.send("Sua sugestão foi enviada!")


# =====================================================
# ENQUETES
# =====================================================

@bot.command()
async def poll(ctx, *, question):
    embed = discord.Embed(
        title="📊 Enquete",
        description=question,
        color=discord.Color.blurple()
    )

    message = await ctx.send(embed=embed)

    await message.add_reaction("👍")
    await message.add_reaction("👎")


# =====================================================
# UTILITÁRIOS
# =====================================================

@bot.command()
async def userinfo(ctx, member: discord.Member = None):
    member = member or ctx.author

    embed = discord.Embed(
        title=f"👤 {member}",
        color=discord.Color.blurple()
    )

    embed.set_thumbnail(url=member.display_avatar.url)

    embed.add_field(
        name="ID",
        value=member.id
    )

    embed.add_field(
        name="Conta criada",
        value=member.created_at.strftime("%d/%m/%Y")
    )

    embed.add_field(
        name="Entrou no servidor",
        value=member.joined_at.strftime(
            "%d/%m/%Y") if member.joined_at else "Desconhecido"
    )

    await ctx.send(embed=embed)


@bot.command()
async def serverinfo(ctx):
    guild = ctx.guild

    embed = discord.Embed(
        title=f"🌐 {guild.name}",
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="Membros",
        value=guild.member_count
    )

    embed.add_field(
        name="Canais",
        value=len(guild.channels)
    )

    embed.add_field(
        name="Cargos",
        value=len(guild.roles)
    )

    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)

    await ctx.send(embed=embed)


@bot.command()
async def talk(ctx, *, message):
    await ctx.send(message)


# =====================================================
# ERROS
# =====================================================

@ban.error
@kick.error
@timeout.error
@warn.error
@warnings.error
@clear.error
@discountcheck.error
async def moderation_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        return await ctx.send("Você não tem permissão para isso.")

    if isinstance(error, commands.MissingRequiredArgument):
        return await ctx.send("Está faltando um argumento.")

    if isinstance(error, commands.BadArgument):
        return await ctx.send("Não consegui identificar o usuário ou valor informado.")

    await ctx.send("Ocorreu um erro ao executar o comando.")


# =====================================================
# INICIALIZAÇÃO
# =====================================================


bot.run("token code" \
"")
