"""Idempotent seed data.

Run with: python seed.py

Creates:
  - 3 learner users sharing one demo password (printed at the end)
  - 3 courses, each exercising a different rule path (timed/multi-attempt
    with cooldown; untimed/unlimited; strict single-attempt)
  - 5 modules per course with real prose content
  - A bank of 40 active questions per course (well above the draw of 10),
    spread across 4 topics, all 3 difficulties, all 3 question types
  - A few historical attempts for the first user: one passed, one
    failed, one expired

Safe to re-run: users/courses/modules are upserted by their natural key,
questions are skipped if a question with identical text already exists
for that course, and the historical attempts are only created once.
"""
from __future__ import annotations

from datetime import timedelta

from app import create_app
from app.extensions import db
from app.models.attempt import Attempt
from app.models.course import Course, Module, ModuleProgress
from app.models.enums import AttemptStatus, Difficulty, QuestionType
from app.models.question import Option, Question
from app.models.user import User
from app.services.content import sanitize_html
from app.services.grading import finalize_attempt
from app.services.question_bank import validate_question
from app.services.selection import start_new_attempt
from app.services.time_utils import utcnow

DEMO_PASSWORD = "TrainingDemo!2026"

EASY, MEDIUM, HARD = Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD


# ---------------------------------------------------------------------------
# Upsert helpers
# ---------------------------------------------------------------------------

def get_or_create_user(email: str, full_name: str) -> User:
    user = User.query.filter_by(email=email).first()
    if user is None:
        user = User(email=email, full_name=full_name)
        user.set_password(DEMO_PASSWORD)
        db.session.add(user)
        db.session.flush()
    return user


def get_or_create_course(code: str, **fields) -> Course:
    course = Course.query.filter_by(code=code).first()
    if course is None:
        course = Course(code=code, **fields)
        db.session.add(course)
        db.session.flush()
    else:
        for key, value in fields.items():
            setattr(course, key, value)
    return course


def get_or_create_module(
    course: Course,
    order_index: int,
    title: str,
    raw_html: str,
    estimated_minutes: int,
) -> Module:
    module = Module.query.filter_by(course_id=course.id, order_index=order_index).first()
    content_html = sanitize_html(raw_html)
    if module is None:
        module = Module(
            course_id=course.id,
            order_index=order_index,
            title=title,
            content_html=content_html,
            estimated_minutes=estimated_minutes,
        )
        db.session.add(module)
    else:
        module.title = title
        module.content_html = content_html
        module.estimated_minutes = estimated_minutes
    return module


def add_single_choice(course, topic, difficulty, text, correct, wrongs, explanation):
    if Question.query.filter_by(course_id=course.id, text=text).first():
        return
    q = Question(
        course_id=course.id, topic=topic, difficulty=difficulty,
        qtype=QuestionType.SINGLE_CHOICE, text=text, explanation=explanation,
    )
    q.options.append(Option(text=correct, is_correct=True))
    for w in wrongs:
        q.options.append(Option(text=w, is_correct=False))
    validate_question(q)
    db.session.add(q)


def add_true_false(course, topic, difficulty, text, is_true, explanation):
    if Question.query.filter_by(course_id=course.id, text=text).first():
        return
    q = Question(
        course_id=course.id, topic=topic, difficulty=difficulty,
        qtype=QuestionType.TRUE_FALSE, text=text, explanation=explanation,
    )
    q.options.append(Option(text="True", is_correct=is_true))
    q.options.append(Option(text="False", is_correct=not is_true))
    validate_question(q)
    db.session.add(q)


def add_multi_select(course, topic, difficulty, text, corrects, incorrects, explanation):
    if Question.query.filter_by(course_id=course.id, text=text).first():
        return
    q = Question(
        course_id=course.id, topic=topic, difficulty=difficulty,
        qtype=QuestionType.MULTI_SELECT, text=text, explanation=explanation,
    )
    for c in corrects:
        q.options.append(Option(text=c, is_correct=True))
    for i in incorrects:
        q.options.append(Option(text=i, is_correct=False))
    validate_question(q)
    db.session.add(q)


def mark_all_modules_complete(user: User, course: Course, when):
    for module in course.modules:
        progress = ModuleProgress.query.filter_by(user_id=user.id, module_id=module.id).first()
        if progress is None:
            progress = ModuleProgress(user_id=user.id, module_id=module.id)
            db.session.add(progress)
        progress.first_viewed_at = when
        progress.completed_at = when + timedelta(minutes=module.estimated_minutes)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def seed_users():
    users = [
        get_or_create_user("alice.morgan@example.com", "Alice Morgan"),
        get_or_create_user("ben.oduya@example.com", "Ben Oduya"),
        get_or_create_user("chen.wei@example.com", "Chen Wei"),
    ]
    db.session.commit()
    return users


# ---------------------------------------------------------------------------
# Courses
# ---------------------------------------------------------------------------

def seed_courses():
    course1 = get_or_create_course(
        "SEC-AWARE",
        title="Information Security Awareness",
        description=(
            "A practical introduction to recognising and responding to everyday "
            "security threats: phishing, weak credentials, and physical risks."
        ),
        category="Security",
        estimated_minutes=45,
        is_active=True,
        question_count=10,
        pass_mark_percent=70.0,
        time_limit_minutes=20,
        max_attempts=3,
        cooldown_minutes=60,
        shuffle_options=True,
        show_answers_after_submit=True,
        requires_all_modules=True,
    )

    course2 = get_or_create_course(
        "DATA-PROT",
        title="Data Protection Fundamentals",
        description=(
            "Core data protection principles, individual rights, breach basics, "
            "and safe handling of personal data in day-to-day work."
        ),
        category="Compliance",
        estimated_minutes=40,
        is_active=True,
        question_count=10,
        pass_mark_percent=70.0,
        time_limit_minutes=None,
        max_attempts=None,
        cooldown_minutes=None,
        shuffle_options=True,
        show_answers_after_submit=True,
        requires_all_modules=True,
    )

    course3 = get_or_create_course(
        "INC-RESP",
        title="Incident Response Essentials",
        description=(
            "How incidents are identified, contained, and closed out — and why "
            "clear communication matters throughout. A stricter, single-attempt "
            "assessment for a course aimed at first responders."
        ),
        category="Security",
        estimated_minutes=50,
        is_active=True,
        question_count=10,
        pass_mark_percent=80.0,
        time_limit_minutes=15,
        max_attempts=1,
        cooldown_minutes=None,
        shuffle_options=True,
        show_answers_after_submit=False,
        requires_all_modules=True,
    )

    db.session.commit()
    return course1, course2, course3


# ---------------------------------------------------------------------------
# Modules
# ---------------------------------------------------------------------------

def seed_modules_course1(course):
    get_or_create_module(course, 1, "Why Security Awareness Matters", """
        <p>Most breaches don't start with an exotic exploit — they start with a person.
        An attacker who can trick one employee into clicking a link, sharing a
        password, or plugging in a rogue USB drive often has an easier path in
        than one who tries to break through a firewall.</p>
        <p>This course covers the everyday habits that close that path: spotting
        phishing and social engineering, using strong authentication, protecting
        devices and physical spaces, and reporting anything unusual quickly. None
        of it requires technical expertise — it requires attention and a habit of
        asking "does this look right?"</p>
        <p>By the end of this course you'll sit a short assessment covering these
        areas. You can retake it if you don't pass the first time.</p>
    """, 5)

    get_or_create_module(course, 2, "Recognising Phishing and Social Engineering", """
        <p>Phishing is still the most common way attackers get an initial foothold,
        because email is cheap to send and easy to personalise. A convincing
        phishing message usually combines a plausible pretext (an invoice, a
        password reset, a message from "IT") with urgency — act now, or something
        bad happens.</p>
        <h3>Common red flags</h3>
        <ul>
          <li>A sender address that doesn't quite match the organisation it claims to be from</li>
          <li>Generic greetings like "Dear Customer" instead of your name</li>
          <li>Unexpected attachments or links, especially with pressure to act immediately</li>
          <li>Requests for credentials, payment details, or gift cards</li>
        </ul>
        <p>Social engineering isn't limited to email. <strong>Vishing</strong> uses
        phone calls, <strong>pretexting</strong> uses a fabricated scenario to
        extract information, and <strong>whaling</strong> specifically targets
        senior executives with tailored, higher-stakes lures. If something feels
        off, verify it through a separate, known-good channel before acting.</p>
    """, 8)

    get_or_create_module(course, 3, "Passwords, MFA and Access Control", """
        <p>A strong, unique password per account is the baseline. The real risk of
        reusing passwords isn't that any single password is weak — it's that a
        breach at one site can be used to unlock every other account where you
        reused it, an attack known as <strong>credential stuffing</strong>.</p>
        <p>Multi-factor authentication (MFA) adds a second, independent proof of
        identity — something you have (a code, a hardware key) or something you
        are (a fingerprint) — on top of your password. Even if a password leaks,
        MFA usually stops it being used on its own.</p>
        <p>A password manager makes unique passwords practical by generating and
        storing them for you, so you only need to remember one strong master
        password. If you ever suspect an account has been compromised, change the
        password immediately and make sure MFA is enabled.</p>
    """, 8)

    get_or_create_module(course, 4, "Protecting Devices and Physical Workspaces", """
        <p>Digital security has a physical side. Locking your screen when you step
        away — even briefly — prevents casual snooping or tampering. Leaving
        sensitive documents visible on a desk, or on a shared printer, creates the
        same kind of exposure as a weak password.</p>
        <p><strong>Tailgating</strong> — letting someone follow you through a
        secure door without their own access — is a simple but effective way for
        an unauthorised person to get inside. It's fine, and expected, to ask
        someone to badge in themselves.</p>
        <p>Unknown USB drives should never be plugged into a work device; they're
        a classic way to deliver malware. On public Wi-Fi, avoid sensitive work
        without a VPN, since traffic on an open network can potentially be
        intercepted. If a device is lost or stolen, report it immediately —
        encryption only protects data if the device is locked or powered off.</p>
    """, 8)

    get_or_create_module(course, 5, "Reporting and Responding to Incidents", """
        <p>The single most useful habit in this course is reporting quickly. A
        "near miss" — a phishing email you almost clicked, a door you almost
        tailgated through — is exactly as valuable to report as a confirmed
        incident, because it helps the security team see patterns before they
        become real damage.</p>
        <p>A healthy reporting culture is blameless: the goal of a report is to
        respond quickly and reduce harm, not to assign blame. Delaying a report
        to "investigate it yourself first" mainly gives an attacker more time.</p>
        <p>When you report something, include what you observed, when, and which
        systems or accounts might be affected — then let the security team take
        it from there. You're now ready for the assessment.</p>
    """, 6)


def seed_modules_course2(course):
    get_or_create_module(course, 1, "What Is Personal Data?", """
        <p>Personal data is any information relating to an identified or
        identifiable individual — not just obviously sensitive things like health
        records, but also names, email addresses, IP addresses, and employee IDs
        when they can be linked back to a person.</p>
        <p>This course covers the core principles that govern how personal data
        should be collected and used, the rights individuals have over their own
        data, what counts as a breach, and how to handle data safely day to day.
        None of this requires legal expertise — it requires knowing when to pause
        and check before sharing or storing personal data.</p>
    """, 5)

    get_or_create_module(course, 2, "Core Data Protection Principles", """
        <p>A small set of principles underpins most data protection frameworks:</p>
        <ul>
          <li><strong>Data minimisation</strong> — collect only what's needed for the stated purpose</li>
          <li><strong>Accuracy</strong> — keep data correct and up to date</li>
          <li><strong>Storage limitation</strong> — don't keep data longer than necessary</li>
          <li><strong>Integrity and confidentiality</strong> — protect data with appropriate access controls and encryption</li>
        </ul>
        <p>Two related concepts are worth knowing: <strong>pseudonymisation</strong>
        replaces identifying fields with a reference that can be reversed with
        extra information kept separately, while genuinely <strong>anonymised</strong>
        data can no longer identify anyone at all, even indirectly.</p>
    """, 8)

    get_or_create_module(course, 3, "Data Subject Rights", """
        <p>Individuals generally have a set of rights over their own data,
        including the right of access (finding out what's held about them), the
        right to rectification (correcting inaccurate data), and the right to
        erasure — sometimes called the "right to be forgotten."</p>
        <p>These rights aren't absolute. A request to delete data might be limited
        by a legal retention obligation or an ongoing legal claim, and any such
        request should go through the organisation's designated privacy process
        rather than being handled informally by whoever receives it.</p>
        <p>Data portability lets someone receive their data in a common format to
        move to another provider, and the right to object lets them push back on
        certain uses of their data, such as direct marketing.</p>
    """, 8)

    get_or_create_module(course, 4, "Understanding Data Breaches", """
        <p>A personal data breach is any accidental or unlawful loss, alteration,
        disclosure of, or access to personal data — including something as simple
        as an email sent to the wrong recipient, or an unencrypted laptop left on
        a train.</p>
        <p>Many frameworks require breaches meeting certain criteria to be
        reported to a regulator within a short, fixed window — often as little as
        72 hours from becoming aware. That's why speed matters: if you suspect a
        breach, report it immediately through the designated channel rather than
        trying to quietly resolve it yourself first.</p>
        <p>Not every incident meets the formal definition of a reportable breach —
        that assessment is made by the privacy or security team, not by whoever
        first notices something wrong.</p>
    """, 8)

    get_or_create_module(course, 5, "Handling and Retaining Data Safely", """
        <p>Day-to-day data handling is where most real-world risk sits. Sharing
        data with a third party requires confirming there's a lawful basis and
        adequate safeguards first — not just sending it because it was requested.
        Access should follow "least privilege": people get only the data their
        role actually needs.</p>
        <p>A retention schedule defines how long different types of data should be
        kept before secure disposal — shredding paper, securely deleting files.
        Keeping data well beyond its retention period doesn't add safety; it only
        adds risk if that excess data is later exposed.</p>
        <p>Avoid moving personal data outside approved systems — for example,
        emailing a spreadsheet of customer records to a personal account — even
        when it feels like a convenient shortcut.</p>
    """, 8)


def seed_modules_course3(course):
    get_or_create_module(course, 1, "The Incident Response Lifecycle", """
        <p>Most incident response frameworks follow a similar shape: preparation,
        identification, containment, eradication, recovery, and lessons learned.
        This course walks through each phase, with a focus on the judgement calls
        that matter most for a first responder.</p>
        <p>An <strong>event</strong> is any observable occurrence — a login, a
        file access, a network connection. An <strong>incident</strong> is an
        event (or set of events) that negatively affects security. Not every
        event is an incident, but every incident starts as one or more events
        that someone — a person or a monitoring tool — noticed.</p>
    """, 6)

    get_or_create_module(course, 2, "Identifying and Triaging Incidents", """
        <p>Early identification depends on good signals: centralised logging,
        monitoring tools, and staff who know what "unusual" looks like and report
        it. Indicators include unexpected login locations, spikes in outbound
        traffic, or repeated failed logins followed by a success.</p>
        <p><strong>Triage</strong> means quickly assessing and prioritising
        suspected incidents by severity, so the response effort goes where it
        matters most. A <strong>false positive</strong> is an alert with no real
        incident behind it; a <strong>false negative</strong> — a real incident
        that triggers no alert — is generally the more dangerous failure, since
        no one is looking for it.</p>
    """, 10)

    get_or_create_module(course, 3, "Containment and Eradication", """
        <p>Containment limits the spread and impact of an incident — isolating an
        affected host, disabling a compromised account — without necessarily
        fixing the root cause yet. Short-term containment (acting fast) is often
        followed by longer-term containment while a full fix is prepared.</p>
        <p>Before wiping or rebuilding a compromised system, preserve evidence —
        disk images, logs — for the investigation. Acting too aggressively too
        early can destroy exactly the evidence needed to understand what
        happened.</p>
        <p>Eradication removes the root cause: patching the exploited
        vulnerability, resetting compromised credentials, and confirming the
        attacker's access method — not just its visible symptoms — is fully
        removed.</p>
    """, 10)

    get_or_create_module(course, 4, "Recovery and Lessons Learned", """
        <p>Recovery restores affected systems safely to normal operation —
        validating that a rebuilt or restored system is genuinely clean before
        reconnecting it, then monitoring closely afterwards for signs the threat
        has returned.</p>
        <p>A lessons-learned review happens after resolution and should be
        blameless: the goal is honest identification of what was missed and what
        would have helped contain the incident faster, feeding into updated
        policies, training, or technical controls — not identifying who to blame.</p>
    """, 8)

    get_or_create_module(course, 5, "Communication and Escalation", """
        <p>During an incident, communication should run through a designated lead
        or predefined channel, not through whoever feels like sending an update.
        Clear internal communication avoids duplicated or conflicting actions
        between people working the same incident.</p>
        <p>An escalation path defines who to involve, and when, based on
        severity. Deciding whether and when to notify affected customers or
        regulators is a joint call between legal, communications, and security —
        and can carry strict legal deadlines. If you're ever unsure whether
        something needs escalating, the safer choice is to escalate it and let
        the response team assess it.</p>
    """, 8)


# ---------------------------------------------------------------------------
# Question banks (10 per topic x 4 topics = 40 per course)
# ---------------------------------------------------------------------------

def seed_questions_course1(c):
    T1 = "Phishing & Social Engineering"
    add_single_choice(c, T1, EASY, "Which of the following is the most common way attackers initially deliver phishing content?",
        "Email", ["Physical mail", "Fax", "In-person visit"],
        "Email remains the dominant phishing delivery channel because it's cheap, scalable, and can be personalised.")
    add_single_choice(c, T1, EASY, "You receive an email urging you to 'act now or your account will be closed within 1 hour.' This kind of pressure is best described as:",
        "Manufactured urgency, a classic phishing tactic", ["A routine IT notice", "A legally required warning", "Evidence the email is genuine"],
        "Urgency is used deliberately to stop people from pausing to verify a request.")
    add_true_false(c, T1, EASY, "Checking that a sender's display name matches a colleague's name is enough to confirm an email is genuine.",
        False, "Display names can be spoofed easily; check the actual email address and domain instead.")
    add_single_choice(c, T1, MEDIUM, "'Vishing' refers to phishing conducted over:",
        "Voice calls", ["Video conferencing only", "Instant messaging only", "Postal mail"],
        "Vishing combines 'voice' and 'phishing' — social engineering carried out by phone.")
    add_single_choice(c, T1, MEDIUM, "An attacker who calls pretending to be from IT support and asks for your password is using:",
        "Pretexting", ["Baiting", "Tailgating", "Whaling"],
        "Pretexting means fabricating a plausible scenario to extract information.")
    add_multi_select(c, T1, MEDIUM, "Which of these are common red flags in a phishing email? (select all that apply)",
        ["Mismatched sender domain", "Generic greeting like 'Dear User'", "Unexpected attachment"], ["Company logo in the header"],
        "Logos are trivial to copy; domain mismatches, generic greetings and unexpected attachments are more reliable signals.")
    add_single_choice(c, T1, HARD, "'Whaling' specifically targets:",
        "Senior executives", ["Random consumers", "New hires only", "IT administrators only"],
        "Whaling is a tailored phishing attack aimed at high-value targets like executives.")
    add_true_false(c, T1, HARD, "A phishing link can appear to point to a trusted domain while actually redirecting to a lookalike domain.",
        True, "Display text and the actual destination URL can differ — always check the real link target.")
    add_multi_select(c, T1, HARD, "Which actions should you take if you suspect you clicked a phishing link? (select all that apply)",
        ["Disconnect from the network", "Report it to IT/security", "Change any passwords you entered"], ["Ignore it if nothing seems wrong"],
        "Fast containment and reporting limit potential damage even if nothing looks wrong yet.")
    add_single_choice(c, T1, EASY, "The safest way to check a suspicious link's real destination without clicking it is to:",
        "Hover over it to preview the URL", ["Click it quickly then close the tab", "Forward it to a friend to check", "Reply asking if it's legitimate"],
        "Hovering (or long-pressing on mobile) previews the real destination without visiting it.")

    T2 = "Password & Access Security"
    add_single_choice(c, T2, EASY, "Which of these is the strongest password practice?",
        "A unique, long passphrase for each account", ["Reusing one strong password everywhere", "A short password with substituted symbols like p@ss1", "Writing passwords on a sticky note at your desk"],
        "Uniqueness matters as much as strength — reuse means one breach compromises many accounts.")
    add_true_false(c, T2, EASY, "Multi-factor authentication (MFA) still helps even if your password is stolen.",
        True, "MFA requires a second factor beyond the password, so a stolen password alone usually isn't enough.")
    add_single_choice(c, T2, EASY, "MFA typically combines a password with:",
        "Something you have or are, like a code or fingerprint", ["A second password", "Your job title", "Your email signature"],
        "MFA combines independent factors: something you know, have, or are.")
    add_single_choice(c, T2, MEDIUM, "The main risk of reusing the same password across multiple sites is:",
        "A breach at one site can compromise all your other accounts", ["It makes your password easier to remember for attackers only", "It slows down your login", "It is against most sites' character limits"],
        "Credential stuffing relies on exactly this kind of password reuse.")
    add_multi_select(c, T2, MEDIUM, "Which of these are examples of 'something you have' MFA factors? (select all that apply)",
        ["A one-time code from an authenticator app", "A hardware security key"], ["Your date of birth", "A memorised PIN alone"],
        "Authenticator codes and hardware keys are things you physically possess; a PIN or date of birth is something you know.")
    add_single_choice(c, T2, MEDIUM, "A password manager primarily helps by:",
        "Generating and storing unique strong passwords per account", ["Automatically changing your passwords every day", "Sharing your password with support staff securely", "Removing the need for MFA"],
        "Password managers make unique, strong passwords practical to use everywhere.")
    add_single_choice(c, T2, HARD, "'Credential stuffing' attacks work by:",
        "Trying username/password pairs leaked from other breaches against your accounts", ["Guessing passwords one character at a time", "Intercepting passwords over an unencrypted network only", "Physically observing you type your password"],
        "Attackers automate testing of previously breached credential pairs against many sites.")
    add_true_false(c, T2, HARD, "Even a very long, complex password provides no protection if it is reused on a site that later suffers a data breach.",
        True, "Strength doesn't help once the exact password has leaked in plaintext or been cracked from a breached hash.")
    add_single_choice(c, T2, EASY, "If you suspect your account credentials were compromised, the first thing you should do is:",
        "Change the password immediately and enable MFA if not already on", ["Wait to see if anything unusual happens", "Tell only close colleagues informally", "Delete the account without reporting it"],
        "Quick action limits the window an attacker has to use the credentials.")
    add_multi_select(c, T2, HARD, "Which practices reduce the risk of credential stuffing against your accounts? (select all that apply)",
        ["Using a unique password per site", "Enabling MFA"], ["Reusing a strong password across sites", "Disabling account lockouts"],
        "Uniqueness and MFA both directly blunt the value of leaked credentials.")

    T3 = "Device & Physical Security"
    add_single_choice(c, T3, EASY, "When you step away from your desk, you should:",
        "Lock your screen", ["Leave it unlocked if you'll be back soon", "Turn off the monitor only", "Cover the keyboard with a cloth"],
        "Locking takes a second and prevents casual access even for a short absence.")
    add_true_false(c, T3, EASY, "It's fine to let someone you don't recognise follow you through a secure door if they look like they belong.",
        False, "This is tailgating — appearance isn't verification; everyone should badge in themselves.")
    add_single_choice(c, T3, EASY, "The security risk of someone following you through a badge-controlled door without their own badge is called:",
        "Tailgating", ["Phishing", "Spoofing", "Whaling"],
        "Tailgating describes gaining physical access by following an authorised person through a controlled entry.")
    add_single_choice(c, T3, MEDIUM, "Plugging an unknown USB drive found in a car park into your work computer is risky because:",
        "It could contain malware designed to compromise your device", ["USB drives cannot carry malicious code", "It will automatically be scanned and made safe by your OS", "It only risks the drive itself, not your computer"],
        "'Dropped USB' is a known social engineering tactic to deliver malware.")
    add_single_choice(c, T3, MEDIUM, "Sensitive documents left visible on your desk when unattended create a risk known as:",
        "A clean-desk violation / visual data exposure", ["A firewall breach", "A DNS leak", "A certificate error"],
        "Physical exposure of sensitive information is a real, common data risk.")
    add_multi_select(c, T3, MEDIUM, "Which of these reduce physical security risk in an office? (select all that apply)",
        ["Locking your screen when away", "Storing sensitive documents in a locked drawer"], ["Leaving printed reports on a shared printer overnight", "Propping open a secure entrance door for convenience"],
        "Locking screens and securing documents reduce exposure; propping doors and leaving printouts increase it.")
    add_single_choice(c, T3, HARD, "Connecting a work laptop to an unknown public Wi-Fi network without a VPN mainly risks:",
        "Interception or manipulation of your network traffic", ["Faster internet speeds only", "Automatic encryption of all traffic", "No risk if the site uses HTTPS for every connection"],
        "Open networks can allow interception of unencrypted traffic and some manipulation even alongside HTTPS.")
    add_true_false(c, T3, HARD, "Encrypting a laptop's hard drive protects the data even if the device is lost or stolen, as long as it is powered off or locked.",
        True, "Full-disk encryption keeps data unreadable without the decryption key, protecting it at rest.")
    add_single_choice(c, T3, EASY, "If your company laptop is lost or stolen, you should:",
        "Report it to IT/security immediately", ["Wait until you're sure it's not just misplaced", "Buy a replacement yourself and say nothing", "Only mention it if asked"],
        "Fast reporting lets IT remotely lock, wipe, or revoke access tied to the device.")
    add_multi_select(c, T3, HARD, "Which of the following are good physical security habits for remote workers? (select all that apply)",
        ["Positioning your screen away from public view", "Using a privacy screen filter in shared spaces"], ["Leaving your laptop unlocked in a cafe while ordering", "Sharing your home Wi-Fi password publicly"],
        "Shoulder-surfing and unattended devices are real risks even outside a traditional office.")

    T4 = "Incident Reporting"
    add_single_choice(c, T4, EASY, "If you notice unusual activity on your account, you should:",
        "Report it to IT/security as soon as possible", ["Wait a few days to see if it happens again", "Only mention it at your next team meeting", "Handle it yourself without telling anyone"],
        "Prompt reporting gives the security team the best chance to limit any damage.")
    add_true_false(c, T4, EASY, "Reporting a security incident quickly, even if you're not fully sure it's serious, is better than waiting.",
        True, "It's always safer to over-report than to delay while trying to be certain.")
    add_single_choice(c, T4, EASY, "A 'near miss' in security terms means:",
        "An incident that almost happened but was caught in time", ["An incident that has already caused major damage", "A scheduled security test", "A password that nearly expired"],
        "Near misses are valuable early warning signs worth reporting just like real incidents.")
    add_single_choice(c, T4, MEDIUM, "Employees who report mistakes (like clicking a phishing link) without fear of punishment reflects a healthy:",
        "Just/blameless reporting culture", ["Zero-tolerance policy", "Compliance audit", "Incident backlog"],
        "Blameless reporting encourages honesty, which speeds up detection and response.")
    add_single_choice(c, T4, MEDIUM, "The main purpose of an incident report is to:",
        "Enable a timely, informed response and reduce harm", ["Assign blame to the employee involved", "Create paperwork for compliance only", "Delay the investigation until more evidence appears"],
        "Reports exist to trigger a fast, effective response — not to punish the reporter.")
    add_multi_select(c, T4, MEDIUM, "Which of these should be included when reporting a suspected security incident? (select all that apply)",
        ["What you observed and when", "Any systems or accounts potentially affected"], ["Your personal opinion on who is to blame", "Unrelated general feedback about the IT department"],
        "Factual, specific detail helps responders act quickly; blame and unrelated feedback don't.")
    add_single_choice(c, T4, HARD, "Delaying an incident report to 'investigate it yourself first' mainly risks:",
        "Giving an attacker more time to cause damage or spread", ["Nothing, since investigation is always better done alone", "Making the eventual report more accurate", "Reducing the workload for the security team"],
        "Time is the key variable in limiting an incident's impact.")
    add_true_false(c, T4, HARD, "An incident report should include speculation about the attacker's identity even without evidence.",
        False, "Reports should stick to observed facts; unfounded speculation can mislead the investigation.")
    add_single_choice(c, T4, EASY, "Who should you typically contact first to report a suspected security incident at work?",
        "Your IT or security team via the designated channel", ["A personal friend outside the company", "The attacker, to ask them to stop", "No one, unless it happens again"],
        "The designated internal channel ensures the right people can respond quickly.")
    add_multi_select(c, T4, HARD, "Which of the following situations should be reported as potential security incidents? (select all that apply)",
        ["A colleague's account sending unusual emails", "A lost company device"], ["A planned software update notification", "A routine password expiry reminder"],
        "Unusual account behaviour and lost devices are genuine risk signals; routine notices are not.")


def seed_questions_course2(c):
    T1 = "Data Protection Principles"
    add_single_choice(c, T1, EASY, "The principle of 'data minimisation' means organisations should:",
        "Collect only the personal data actually needed for the stated purpose", ["Collect as much data as possible in case it's useful later", "Store data indefinitely for safety", "Share all data with every department by default"],
        "Minimisation limits both risk and the impact of any future breach.")
    add_true_false(c, T1, EASY, "Personal data should only be used for the purpose it was originally collected for, unless there's a valid additional basis.",
        True, "This is the purpose limitation principle — reusing data for unrelated purposes needs its own justification.")
    add_single_choice(c, T1, EASY, "'Personal data' generally refers to:",
        "Any information relating to an identified or identifiable individual", ["Only financial information", "Only data marked 'confidential'", "Only data stored on paper"],
        "The definition is broad and covers far more than obviously sensitive fields.")
    add_single_choice(c, T1, MEDIUM, "The principle of 'accuracy' in data protection requires organisations to:",
        "Keep personal data correct and up to date, correcting errors without undue delay", ["Encrypt all data regardless of accuracy", "Delete data as soon as it's collected", "Only collect data from public sources"],
        "Accuracy protects individuals from decisions made on wrong information.")
    add_single_choice(c, T1, MEDIUM, "'Storage limitation' means personal data should:",
        "Not be kept longer than necessary for its purpose", ["Always be stored for at least ten years", "Be stored only on local hard drives", "Never be deleted once collected"],
        "Keeping data beyond its useful life only adds risk without benefit.")
    add_multi_select(c, T1, MEDIUM, "Which of these are recognised data protection principles? (select all that apply)",
        ["Data minimisation", "Storage limitation", "Accuracy"], ["Maximum data retention"],
        "There is no principle favouring maximum retention — the opposite is true.")
    add_single_choice(c, T1, HARD, "Processing personal data 'lawfully, fairly and transparently' mainly means:",
        "Individuals understand how and why their data is used, and it's handled within legal grounds", ["Only lawyers may access the data", "Data can be used for any purpose once collected lawfully", "Transparency is optional if the data is anonymised"],
        "Transparency and a valid legal basis are both required, not just one or the other.")
    add_true_false(c, T1, HARD, "Anonymised data that can no longer identify an individual, even indirectly, generally falls outside data protection rules.",
        True, "Once data is truly anonymised and irreversible, it's no longer 'personal data.'")
    add_single_choice(c, T1, EASY, "'Pseudonymisation' means:",
        "Replacing identifying fields with a reversible reference so the data isn't directly attributable without extra information", ["Permanently deleting all identifying information", "Publishing data anonymously with no way to reverse it", "Encrypting a full database with a single key"],
        "Pseudonymised data can still be re-identified using separately held information, unlike true anonymisation.")
    add_multi_select(c, T1, HARD, "Which measures support the 'integrity and confidentiality' principle? (select all that apply)",
        ["Access controls limiting who can view data", "Encryption of sensitive data"], ["Sharing data freely across all teams", "Storing passwords in plain text for convenience"],
        "Access controls and encryption protect data; unrestricted sharing and plaintext storage undermine it.")

    T2 = "Data Subject Rights"
    add_single_choice(c, T2, EASY, "The right that lets an individual ask what personal data an organisation holds about them is the:",
        "Right of access", ["Right to advertise", "Right to encryption", "Right to anonymity"],
        "The right of access lets individuals see what data is held and how it's used.")
    add_true_false(c, T2, EASY, "Individuals generally have the right to ask an organisation to correct inaccurate personal data about them.",
        True, "This is the right to rectification.")
    add_single_choice(c, T2, EASY, "The 'right to erasure' is sometimes known as:",
        "The right to be forgotten", ["The right to publish", "The right to encrypt", "The right to backup"],
        "Both terms describe the same right to have personal data deleted in appropriate circumstances.")
    add_single_choice(c, T2, MEDIUM, "If a customer asks to have their data deleted, an organisation should:",
        "Assess the request against any legal retention obligations before acting", ["Always refuse to avoid losing records", "Delete every record about that customer immediately without review", "Ignore the request unless it's repeated three times"],
        "Erasure requests are usually honoured, but only after checking for legal reasons to retain some data.")
    add_single_choice(c, T2, MEDIUM, "The right to 'data portability' allows an individual to:",
        "Receive their data in a common format to transfer to another provider", ["Demand a paper copy be mailed only", "Prevent any company from ever processing their data", "Sell their data to a third party through the company"],
        "Portability supports moving data between providers in a usable format.")
    add_multi_select(c, T2, MEDIUM, "Which of these are typically recognised data subject rights? (select all that apply)",
        ["Right of access", "Right to rectification", "Right to erasure"], ["Right to unlimited free products"],
        "The listed rights concern control over one's own data, not entitlement to products.")
    add_single_choice(c, T2, HARD, "An individual's 'right to object' most directly allows them to:",
        "Object to certain types of processing, such as direct marketing", ["Prevent the organisation from ever storing backups", "Demand a refund for a product", "Require the company to hire a specific vendor"],
        "The right to object targets specific processing activities like marketing, not all data handling.")
    add_true_false(c, T2, HARD, "The right to erasure is absolute and must always be honoured regardless of other legal obligations.",
        False, "It can be limited by legal retention requirements, ongoing claims, or other legitimate grounds.")
    add_single_choice(c, T2, EASY, "If an employee receives a data subject request, the best first step is usually to:",
        "Route it to the designated privacy/data protection contact or process", ["Handle it informally and not tell anyone", "Delete the requester's data immediately without checks", "Ignore it since it's not part of their job"],
        "Requests need proper handling through the correct process, not ad hoc individual decisions.")
    add_multi_select(c, T2, HARD, "Which factors might legitimately delay or limit fulfilling an erasure request? (select all that apply)",
        ["A legal obligation to retain the records", "An ongoing legal claim involving the data"], ["The request being inconvenient to process", "Staff being too busy that week"],
        "Only legitimate legal or contractual grounds justify limiting an erasure request.")

    T3 = "Data Breaches"
    add_single_choice(c, T3, EASY, "A 'personal data breach' occurs when:",
        "Personal data is accidentally or unlawfully lost, altered, disclosed, or accessed", ["Any employee changes their own password", "A backup is scheduled and completed successfully", "A report is generated on time"],
        "The definition covers a wide range of accidental and unlawful events, not just theft.")
    add_true_false(c, T3, EASY, "Sending a report containing personal data to the wrong recipient by email can count as a data breach.",
        True, "Accidental disclosure to the wrong recipient is one of the most common breach types.")
    add_single_choice(c, T3, EASY, "If you suspect a data breach, you should:",
        "Report it immediately through the designated channel", ["Try to fix it quietly on your own first", "Wait until the end of the week to mention it", "Only report it if data was definitely misused"],
        "Fast reporting matters because notification deadlines can be very short.")
    add_single_choice(c, T3, MEDIUM, "Many data protection laws require breaches meeting certain criteria to be reported to a regulator within:",
        "A short fixed window, often 72 hours of becoming aware", ["One calendar year", "No fixed timeframe at all", "Only if the media finds out first"],
        "72 hours is a common statutory benchmark in several data protection frameworks.")
    add_single_choice(c, T3, MEDIUM, "A lost unencrypted laptop containing customer records is an example of a breach affecting:",
        "Confidentiality and availability of the data", ["Only the device's resale value", "Nothing, since laptops are replaceable", "Only the IT department's budget"],
        "Unencrypted data on a lost device is exposed to whoever finds it, affecting confidentiality and access.")
    add_multi_select(c, T3, MEDIUM, "Which of these are examples of a personal data breach? (select all that apply)",
        ["A misdirected email containing customer data", "A stolen unencrypted device with personal records"], ["A scheduled system maintenance window", "A password reset requested by the account owner"],
        "Genuine breaches involve unintended exposure or loss, not routine, authorised activity.")
    add_single_choice(c, T3, HARD, "In breach response, 'containment' primarily refers to:",
        "Limiting the breach's ongoing impact, e.g. revoking access or isolating systems", ["Writing the final report only", "Informing the press immediately", "Deleting all evidence to simplify the investigation"],
        "Containment is about stopping ongoing harm quickly, before full investigation and reporting.")
    add_true_false(c, T3, HARD, "Not every security incident meets the legal definition of a reportable personal data breach.",
        True, "Some incidents don't involve personal data, or don't meet the risk threshold for mandatory reporting.")
    add_single_choice(c, T3, EASY, "Who typically decides whether a suspected breach must be reported to a regulator or affected individuals?",
        "The organisation's designated privacy/security team following an assessment", ["Whichever employee discovered it, on their own", "The individual whose data was affected, informally", "No one; reporting is always optional"],
        "This is a formal risk assessment, not an individual, informal decision.")
    add_multi_select(c, T3, HARD, "Which actions are appropriate immediately after discovering a likely data breach? (select all that apply)",
        ["Preserve evidence of what happened", "Notify the designated internal contact promptly"], ["Delete logs to reduce clutter", "Discuss the details publicly on social media"],
        "Preserving evidence and prompt internal notification support a proper, contained response.")

    T4 = "Data Handling & Retention"
    add_single_choice(c, T4, EASY, "Before sharing personal data with a third-party vendor, you should:",
        "Confirm there's a lawful basis and appropriate safeguards in place", ["Just send it if the vendor asks nicely", "Assume it's fine since the vendor is external", "Only check afterwards if there's a problem"],
        "Checks should happen before sharing, not after something goes wrong.")
    add_true_false(c, T4, EASY, "Personal data should be disposed of securely (e.g. shredding, secure deletion) once it's no longer needed.",
        True, "Secure disposal prevents recovered data from creating risk after its useful life.")
    add_single_choice(c, T4, EASY, "A retention schedule defines:",
        "How long different types of data should be kept before secure disposal", ["The order in which emails are read", "The colour-coding of physical filing cabinets", "The company's holiday calendar"],
        "Retention schedules set clear timeframes for keeping and then disposing of data.")
    add_single_choice(c, T4, MEDIUM, "Sending a spreadsheet of customer personal data to a personal (non-work) email account is:",
        "A data handling violation that risks losing control of the data", ["A recommended backup practice", "Required for remote work", "Harmless as long as the file is password protected with '1234'"],
        "Moving data outside approved systems removes the organisation's ability to control or secure it.")
    add_single_choice(c, T4, MEDIUM, "'Least privilege' access to personal data means:",
        "Staff can access only the data needed for their specific role", ["Everyone gets full access by default for convenience", "Access is granted based on seniority alone", "Only IT staff may ever view any data"],
        "Least privilege limits exposure by restricting access to what's actually needed.")
    add_multi_select(c, T4, MEDIUM, "Which of these are good practices when handling personal data? (select all that apply)",
        ["Encrypting sensitive files in transit and at rest", "Sharing data only on a need-to-know basis"], ["Keeping data forever in case it's useful", "Emailing spreadsheets of customer data to personal accounts"],
        "Encryption and need-to-know sharing reduce risk; indefinite retention and personal-account transfers increase it.")
    add_single_choice(c, T4, HARD, "Retaining customer data well beyond its stated retention period without justification mainly increases:",
        "Legal and security risk if the excess data is breached or misused", ["Customer satisfaction scores", "Data accuracy over time automatically", "Storage cost efficiency"],
        "Excess retention creates exposure without a corresponding benefit.")
    add_true_false(c, T4, HARD, "Data can sometimes be retained longer than a standard schedule if there is a specific legal or contractual reason.",
        True, "Legal holds or contractual obligations can justify an exception to the standard schedule.")
    add_single_choice(c, T4, EASY, "Printed documents containing personal data that are no longer needed should be:",
        "Shredded or disposed of via a secure confidential waste process", ["Placed in the general recycling bin", "Left on a desk for someone else to deal with", "Kept indefinitely just in case"],
        "Secure disposal prevents sensitive paper records from being recovered by others.")
    add_multi_select(c, T4, HARD, "Which situations call for extra caution when handling personal data? (select all that apply)",
        ["Transferring data to a new third-party vendor", "Exporting a large dataset to a personal device"], ["Viewing your own data that you're authorised to access", "Using a company-approved secure file share for work purposes"],
        "New transfers and personal-device exports carry the most risk; authorised, approved-system use does not.")


def seed_questions_course3(c):
    T1 = "Incident Identification"
    add_single_choice(c, T1, EASY, "The first phase of most incident response frameworks is:",
        "Preparation", ["Eradication", "Public disclosure", "Litigation"],
        "Preparation — tools, training, playbooks — happens before any incident occurs.")
    add_true_false(c, T1, EASY, "An 'event' and an 'incident' mean exactly the same thing in incident response terminology.",
        False, "An event is any observable occurrence; an incident is an event that negatively affects security.")
    add_single_choice(c, T1, EASY, "Which of these is most likely an early indicator of a security incident?",
        "Unusual login activity from an unfamiliar location", ["A scheduled software update completing normally", "An employee taking planned annual leave", "A routine password expiry reminder"],
        "Anomalous login patterns are a common early signal worth investigating.")
    add_single_choice(c, T1, MEDIUM, "'Triage' in incident response refers to:",
        "Quickly assessing and prioritising suspected incidents by severity", ["Permanently fixing the root cause", "Notifying the media", "Archiving old tickets"],
        "Triage focuses effort on the incidents that matter most, first.")
    add_single_choice(c, T1, MEDIUM, "A key reason to classify incidents by severity is to:",
        "Allocate response resources and urgency appropriately", ["Make the incident log look organised only", "Avoid ever escalating to management", "Reduce the total number of incidents reported"],
        "Severity classification drives how much urgency and resource a response gets.")
    add_multi_select(c, T1, MEDIUM, "Which of these are useful indicators when identifying a possible incident? (select all that apply)",
        ["Unexpected spikes in outbound network traffic", "Multiple failed login attempts followed by a success"], ["A calendar reminder for a team meeting", "A successful, expected software deployment"],
        "Anomalies in traffic or login patterns are meaningful signals; routine, expected activity is not.")
    add_single_choice(c, T1, HARD, "A 'false positive' in incident detection means:",
        "An alert was raised but no actual incident occurred", ["An incident occurred but no alert was raised", "The response team acted too slowly", "The attacker successfully evaded detection"],
        "False positives waste response effort but don't represent a missed real incident.")
    add_true_false(c, T1, HARD, "A 'false negative' — a real incident that produces no alert — is generally more dangerous than a false positive.",
        True, "A false negative means a genuine incident goes unnoticed and unaddressed.")
    add_single_choice(c, T1, EASY, "Who is typically responsible for the initial identification of a potential incident?",
        "Anyone — employees, monitoring tools, or the security team", ["Only the CEO", "Only external auditors", "Only the original attacker"],
        "Identification can come from any source, human or automated.")
    add_multi_select(c, T1, HARD, "Which of the following help improve early incident identification? (select all that apply)",
        ["Centralised logging and monitoring", "Staff trained to recognise and report anomalies"], ["Disabling security alerts to reduce noise", "Ignoring low-severity alerts entirely"],
        "Good visibility and trained staff improve detection; suppressing alerts undermines it.")

    T2 = "Containment & Eradication"
    add_single_choice(c, T2, EASY, "The main goal of the 'containment' phase is to:",
        "Limit the spread and impact of the incident", ["Permanently delete all affected systems", "Publicly announce the incident", "Assign blame to the affected team"],
        "Containment is about stopping the incident from getting worse, quickly.")
    add_true_false(c, T2, EASY, "Isolating an infected machine from the network is a common containment action.",
        True, "Network isolation is one of the most direct ways to stop an incident from spreading.")
    add_single_choice(c, T2, EASY, "'Eradication' in incident response means:",
        "Removing the root cause, such as malware or a compromised account", ["Writing the final report", "Restoring from the most recent backup only", "Notifying customers"],
        "Eradication addresses the underlying cause, not just its visible effects.")
    add_single_choice(c, T2, MEDIUM, "Short-term containment (e.g. isolating a system quickly) is typically followed by:",
        "Longer-term containment while a full fix is prepared", ["Immediate permanent deletion of all logs", "Skipping straight to public disclosure", "No further action being needed"],
        "Short-term containment buys time for a more complete, longer-term fix.")
    add_single_choice(c, T2, MEDIUM, "Before wiping and rebuilding a compromised system, responders should typically:",
        "Preserve evidence for investigation, such as disk images or logs", ["Delete all logs to save space", "Immediately reconnect it to the network", "Skip documentation to save time"],
        "Evidence preserved before rebuilding supports root-cause analysis afterwards.")
    add_multi_select(c, T2, MEDIUM, "Which of these are appropriate containment actions? (select all that apply)",
        ["Disabling a compromised account", "Isolating an affected host from the network"], ["Ignoring the incident until it resolves itself", "Granting the compromised account more privileges"],
        "Disabling access and isolating hosts limit harm; ignoring it or expanding privileges make things worse.")
    add_single_choice(c, T2, HARD, "Acting too aggressively during containment (e.g. shutting systems down immediately) can risk:",
        "Destroying evidence needed for investigation", ["Nothing; faster action is always strictly better", "Making the attacker stop immediately with no downside", "Reducing the need for eradication"],
        "Abrupt shutdowns can wipe volatile evidence like memory contents needed for analysis.")
    add_true_false(c, T2, HARD, "Eradication should confirm the attacker's access method is fully removed, not just the visible symptoms.",
        True, "Removing only symptoms often leaves the door open for the same incident to recur.")
    add_single_choice(c, T2, EASY, "After containment, the next typical phase is:",
        "Eradication", ["Preparation", "Marketing review", "Hiring"],
        "The typical order is containment, then eradication, then recovery.")
    add_multi_select(c, T2, HARD, "Which of these support effective eradication? (select all that apply)",
        ["Patching the exploited vulnerability", "Resetting credentials that may have been compromised"], ["Leaving the original vulnerability unpatched", "Restoring from a backup known to be already infected"],
        "Patching and credential resets close the actual gap; the incorrect options would reintroduce the problem.")

    T3 = "Recovery & Lessons Learned"
    add_single_choice(c, T3, EASY, "The 'recovery' phase focuses on:",
        "Safely restoring affected systems and services to normal operation", ["Identifying the incident for the first time", "Permanently shutting down affected systems", "Ignoring the incident going forward"],
        "Recovery returns systems to normal operation once it's safe to do so.")
    add_true_false(c, T3, EASY, "Systems should be monitored closely for a period after recovery to confirm the threat hasn't returned.",
        True, "Post-recovery monitoring catches any sign of the incident recurring.")
    add_single_choice(c, T3, EASY, "A 'lessons learned' review is typically held:",
        "After the incident is resolved, to improve future response", ["Before the incident occurs", "Only if the incident becomes public", "Instead of containment"],
        "It's a retrospective step that happens once the incident itself is closed.")
    add_single_choice(c, T3, MEDIUM, "One key output of a lessons-learned review is usually:",
        "Action items to improve people, process, or technology gaps", ["A list of employees to discipline", "A press release", "A decision to stop logging incidents"],
        "The review should produce concrete improvements, not blame.")
    add_single_choice(c, T3, MEDIUM, "Restoring a system from backup during recovery requires confirming:",
        "The backup itself is clean and predates the compromise", ["The backup is the most recent one regardless of integrity", "The backup was taken by a specific person", "The system had at least one previous incident"],
        "Restoring from an already-compromised backup would simply reintroduce the problem.")
    add_multi_select(c, T3, MEDIUM, "Which of these are typical activities in the recovery phase? (select all that apply)",
        ["Validating systems are clean before reconnecting them", "Monitoring for signs of reinfection"], ["Deleting the incident record immediately", "Skipping validation to restore service faster"],
        "Validation and monitoring protect against a repeat incident; skipping them or erasing records does not.")
    add_single_choice(c, T3, HARD, "A blameless post-incident review is valuable mainly because:",
        "It encourages honest reporting of contributing factors, improving future response", ["It guarantees no similar incident will ever happen again", "It removes the need for any process changes", "It shortens the incident timeline retroactively"],
        "Honesty in the review process is what actually drives useful improvements.")
    add_true_false(c, T3, HARD, "Lessons-learned findings should feed back into updated policies, training, or technical controls.",
        True, "Otherwise the review produces insight without any lasting improvement.")
    add_single_choice(c, T3, EASY, "Which of these is a reasonable recovery step after eradicating malware from a system?",
        "Restore the system from a known-clean backup or rebuild, then monitor it", ["Reconnect it to the network immediately with no checks", "Delete all related tickets and move on", "Ignore the affected system entirely"],
        "Verified restoration plus monitoring is the safe path back to normal operation.")
    add_multi_select(c, T3, HARD, "Which questions are appropriate for a lessons-learned review? (select all that apply)",
        ["What warning signs were missed?", "What could have contained the incident faster?"], ["Who can we publicly blame?", "How can we avoid ever reporting incidents again?"],
        "Useful reviews focus on process improvement, not blame or discouraging future reporting.")

    T4 = "Communication & Escalation"
    add_single_choice(c, T4, EASY, "During an incident, communication should generally be routed through:",
        "A designated incident response lead or predefined channel", ["Whoever feels like sending an update", "Public social media first", "No one, until it's fully resolved"],
        "A single, defined channel avoids conflicting or inaccurate updates.")
    add_true_false(c, T4, EASY, "Clear internal communication during an incident helps avoid duplicated or conflicting actions.",
        True, "Coordination prevents responders from working at cross purposes.")
    add_single_choice(c, T4, EASY, "'Escalation' in incident response means:",
        "Involving more senior staff or specialists as severity increases", ["Automatically ending the investigation", "Reducing the priority of an incident", "Deleting the incident ticket"],
        "Escalation brings in the right level of expertise and authority as needed.")
    add_single_choice(c, T4, MEDIUM, "Deciding when to notify affected customers about an incident typically involves:",
        "Legal, communications, and security assessing impact and obligations together", ["A single employee deciding informally", "Waiting until customers find out on their own", "Never notifying customers under any circumstances"],
        "Customer notification is a cross-functional decision with legal and reputational weight.")
    add_single_choice(c, T4, MEDIUM, "Sharing incident details externally before it's authorised mainly risks:",
        "Spreading inaccurate information or tipping off an active attacker", ["Speeding up the technical fix", "Nothing of concern", "Automatically satisfying legal obligations"],
        "Premature disclosure can both mislead and compromise an ongoing response.")
    add_multi_select(c, T4, MEDIUM, "Which of these are good incident communication practices? (select all that apply)",
        ["Giving regular, accurate status updates to stakeholders", "Routing external statements through authorised channels"], ["Speculating publicly about the cause before it's confirmed", "Discussing sensitive details in an unrelated public forum"],
        "Regular, accurate, authorised updates support the response; speculation and public leaks undermine it.")
    add_single_choice(c, T4, HARD, "An escalation path/matrix mainly helps by:",
        "Defining who to contact and when, based on incident severity", ["Assigning permanent blame to a specific team", "Replacing the need for technical response entirely", "Guaranteeing media coverage of every incident"],
        "An escalation matrix removes ambiguity about who needs to be involved and when.")
    add_true_false(c, T4, HARD, "Regulatory or legal notification obligations can sometimes require communication on a strict deadline.",
        True, "Some frameworks impose fixed notification windows once a breach is confirmed.")
    add_single_choice(c, T4, EASY, "If you're unsure whether to escalate a suspected incident, the safer choice is usually to:",
        "Escalate it and let the response team assess severity", ["Wait and see if it gets worse first", "Handle it entirely alone without telling anyone", "Only escalate if it makes the news"],
        "It's safer to over-escalate than to sit on a potential incident.")
    add_multi_select(c, T4, HARD, "Which groups might need to be involved in incident communication, depending on severity? (select all that apply)",
        ["Legal/compliance", "Senior leadership"], ["Unrelated external vendors with no involvement", "The general public, before any assessment is done"],
        "Involvement should be scoped to those with a genuine role in, or stake in, the response.")


# ---------------------------------------------------------------------------
# Historical attempts
# ---------------------------------------------------------------------------

def _answer_all(attempt: Attempt, correct: bool):
    """Fill in every AttemptQuestion's answer: correct picks the right
    option(s), incorrect deliberately picks a wrong one, for seeding
    realistic historical results without going through the HTTP layer.
    """
    from app.models.attempt import AttemptAnswer

    for aq in attempt.attempt_questions:
        options_by_id = {o.id: o for o in aq.question.options}
        if correct:
            selected = [oid for oid in aq.option_order if options_by_id[oid].is_correct]
        else:
            wrong = [oid for oid in aq.option_order if not options_by_id[oid].is_correct]
            selected = wrong[:1] if wrong else []
        answer = AttemptAnswer(selected_option_ids=selected)
        aq.answer = answer
        db.session.add(answer)


def seed_historical_attempts(user: User, course_timed, course_strict):
    if Attempt.query.filter_by(user_id=user.id).count() > 0:
        return  # already seeded

    now = utcnow()

    # 1. Expired attempt on the timed, multi-attempt course, ~20 days ago.
    expired = start_new_attempt(user, course_timed)
    expired.started_at = now - timedelta(days=20)
    expired.expires_at = expired.started_at + timedelta(minutes=course_timed.time_limit_minutes)
    _answer_all(expired, correct=False)
    expired.submitted_at = expired.expires_at
    finalize_attempt(expired, AttemptStatus.EXPIRED)
    db.session.commit()

    # 2. Passed attempt on the same course, ~5 days ago.
    passed = start_new_attempt(user, course_timed)
    passed.started_at = now - timedelta(days=5)
    if passed.expires_at:
        passed.expires_at = passed.started_at + timedelta(minutes=course_timed.time_limit_minutes)
    _answer_all(passed, correct=True)
    passed.submitted_at = passed.started_at + timedelta(minutes=12)
    finalize_attempt(passed, AttemptStatus.SUBMITTED)
    db.session.commit()

    # 3. Failed attempt on the strict, single-attempt course, ~7 days ago
    #    (this also demonstrates max_attempts being exhausted).
    failed = start_new_attempt(user, course_strict)
    failed.started_at = now - timedelta(days=7)
    if failed.expires_at:
        failed.expires_at = failed.started_at + timedelta(minutes=course_strict.time_limit_minutes)
    _answer_all(failed, correct=False)
    failed.submitted_at = failed.started_at + timedelta(minutes=9)
    finalize_attempt(failed, AttemptStatus.SUBMITTED)
    db.session.commit()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    app = create_app()
    with app.app_context():
        users = seed_users()
        course1, course2, course3 = seed_courses()

        seed_modules_course1(course1)
        seed_modules_course2(course2)
        seed_modules_course3(course3)
        db.session.commit()

        seed_questions_course1(course1)
        seed_questions_course2(course2)
        seed_questions_course3(course3)
        db.session.commit()

        # First user completes every module across all three courses, so
        # their "requires_all_modules" gate is already satisfied. The
        # other two users are left untouched to demonstrate the
        # not-yet-eligible state.
        when = utcnow() - timedelta(days=30)
        for course in (course1, course2, course3):
            mark_all_modules_complete(users[0], course, when)
        db.session.commit()

        seed_historical_attempts(users[0], course1, course3)

        print("\nSeed complete.")
        print(f"Demo password for all users: {DEMO_PASSWORD}\n")
        print("Users:")
        for u in users:
            print(f"  - {u.email}")
        print("\nCourses:")
        for c in (course1, course2, course3):
            qcount = Question.query.filter_by(course_id=c.id, is_active=True).count()
            print(f"  - {c.code}: {c.title} ({qcount} active questions, draws {c.question_count})")


if __name__ == "__main__":
    main()
