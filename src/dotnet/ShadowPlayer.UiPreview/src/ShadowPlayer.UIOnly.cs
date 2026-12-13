// ShadowPlayer Public Beta 0.0.1.0 — presentation-only preview.
// OpenAI-Codex

using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("ShadowPlayer")]
[assembly: AssemblyDescription("UI-only desktop preview; product features are disabled.")]
[assembly: AssemblyCompany("KingsleyHK0323")]
[assembly: AssemblyProduct("ShadowPlayer Public Beta")]
[assembly: AssemblyCopyright("Copyright KingsleyHK0323")]
[assembly: AssemblyVersion("0.0.1.0")]
[assembly: AssemblyFileVersion("0.0.1.0")]
[assembly: AssemblyInformationalVersion("0.0.1 Public Beta - UI only")]

namespace ShadowPlayer.PublicBeta
{
    internal static class Palette
    {
        internal static readonly Color Background = Color.FromArgb(7, 10, 15);
        internal static readonly Color Sidebar = Color.FromArgb(12, 17, 24);
        internal static readonly Color Surface = Color.FromArgb(17, 24, 32);
        internal static readonly Color Raised = Color.FromArgb(22, 31, 41);
        internal static readonly Color Border = Color.FromArgb(42, 59, 70);
        internal static readonly Color Cyan = Color.FromArgb(80, 223, 222);
        internal static readonly Color CyanDark = Color.FromArgb(18, 91, 96);
        internal static readonly Color Text = Color.FromArgb(231, 240, 245);
        internal static readonly Color Muted = Color.FromArgb(143, 163, 174);
        internal static readonly Color Disabled = Color.FromArgb(99, 114, 123);
        internal static readonly Color Gold = Color.FromArgb(255, 183, 86);
    }

    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm());
        }
    }

    internal sealed class MainForm : Form
    {
        private readonly Panel _pageHost;
        private readonly Label _globalStatus;
        private readonly Button[] _navigation;
        private string _activePage = "Home";
        private string _homeSection = "Overview";

        internal MainForm()
        {
            Text = "ShadowPlayer | 0.0.1 Public Beta | UI only";
            StartPosition = FormStartPosition.CenterScreen;
            MinimumSize = new Size(1180, 760);
            ClientSize = new Size(1540, 860);
            BackColor = Palette.Background;
            ForeColor = Palette.Text;
            Font = new Font("Segoe UI", 9F, FontStyle.Regular, GraphicsUnit.Point);
            Icon = LoadBrandIcon();

            TableLayoutPanel shell = new TableLayoutPanel();
            shell.Dock = DockStyle.Fill;
            shell.Margin = Padding.Empty;
            shell.Padding = new Padding(12);
            shell.ColumnCount = 2;
            shell.RowCount = 1;
            shell.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 230F));
            shell.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            shell.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            Controls.Add(shell);

            Panel sidebar = BuildSidebar(out _navigation);
            shell.Controls.Add(sidebar, 0, 0);

            TableLayoutPanel workspace = new TableLayoutPanel();
            workspace.Dock = DockStyle.Fill;
            workspace.Margin = new Padding(10, 0, 0, 0);
            workspace.RowCount = 2;
            workspace.ColumnCount = 1;
            workspace.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            workspace.RowStyles.Add(new RowStyle(SizeType.Absolute, 34F));
            shell.Controls.Add(workspace, 1, 0);

            _pageHost = new Panel();
            _pageHost.Dock = DockStyle.Fill;
            _pageHost.BackColor = Palette.Background;
            workspace.Controls.Add(_pageHost, 0, 0);

            Panel statusBar = new Panel();
            statusBar.Dock = DockStyle.Fill;
            statusBar.BackColor = Palette.Surface;
            statusBar.Padding = new Padding(12, 0, 12, 0);
            _globalStatus = MakeLabel(
                "UI ONLY  /  Product actions disabled  /  No backend, network, capture, input, files or AI",
                8.5F, Palette.Cyan, FontStyle.Bold);
            _globalStatus.Dock = DockStyle.Fill;
            _globalStatus.TextAlign = ContentAlignment.MiddleLeft;
            statusBar.Controls.Add(_globalStatus);
            workspace.Controls.Add(statusBar, 0, 1);

            ShowPage("Home");
        }

        private static Icon LoadBrandIcon()
        {
            Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("ShadowPlayerAppIcon.ico");
            if (stream == null)
                return (Icon)SystemIcons.Application.Clone();
            using (stream)
            using (Icon embedded = new Icon(stream))
                return (Icon)embedded.Clone();
        }

        private Panel BuildSidebar(out Button[] navigation)
        {
            Panel sidebar = new Panel();
            sidebar.Dock = DockStyle.Fill;
            sidebar.BackColor = Palette.Sidebar;
            sidebar.Padding = new Padding(12);

            TableLayoutPanel layout = new TableLayoutPanel();
            layout.Dock = DockStyle.Fill;
            layout.ColumnCount = 1;
            layout.RowCount = 5;
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 66F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 43F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 28F));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 48F));
            sidebar.Controls.Add(layout);

            Panel brand = new Panel();
            brand.Dock = DockStyle.Fill;
            brand.BackColor = Palette.Sidebar;
            PictureBox logo = new PictureBox();
            logo.Size = new Size(38, 38);
            logo.Location = new Point(0, 8);
            logo.SizeMode = PictureBoxSizeMode.Zoom;
            logo.Image = Icon.ToBitmap();
            brand.Controls.Add(logo);
            Label brandName = MakeLabel("SHADOWPLAYER", 11F, Palette.Text, FontStyle.Bold);
            brandName.Location = new Point(47, 8);
            brandName.Size = new Size(145, 24);
            brand.Controls.Add(brandName);
            Label beta = MakeLabel("0.0.1  /  UI ONLY", 7.5F, Palette.Cyan, FontStyle.Bold);
            beta.Location = new Point(48, 33);
            beta.Size = new Size(145, 18);
            brand.Controls.Add(beta);
            layout.Controls.Add(brand, 0, 0);

            Button profile = MakeButton("KingsleyHK0323  ↗", false, false);
            profile.Dock = DockStyle.Fill;
            layout.Controls.Add(profile, 0, 1);

            Label pages = MakeLabel("PAGES", 8F, Palette.Muted, FontStyle.Bold);
            pages.Dock = DockStyle.Fill;
            pages.TextAlign = ContentAlignment.BottomLeft;
            layout.Controls.Add(pages, 0, 2);

            FlowLayoutPanel nav = new FlowLayoutPanel();
            nav.Dock = DockStyle.Fill;
            nav.FlowDirection = FlowDirection.TopDown;
            nav.WrapContents = false;
            nav.AutoScroll = false;
            nav.BackColor = Palette.Sidebar;
            nav.Padding = Padding.Empty;
            string[] routes = { "Home", "Game Monitor", "Teach", "Imitate", "AI assist", "Learning data" };
            navigation = new Button[routes.Length];
            for (int i = 0; i < routes.Length; i++)
            {
                Button item = MakeButton(routes[i], true, false);
                item.Width = 192;
                item.Height = 42;
                item.Margin = new Padding(0, 3, 0, 3);
                string route = routes[i];
                item.Click += delegate { ShowPage(route); };
                navigation[i] = item;
                nav.Controls.Add(item);
            }
            layout.Controls.Add(nav, 0, 3);

            Button settings = MakeButton("Settings", true, false);
            settings.Dock = DockStyle.Fill;
            settings.Click += delegate
            {
                using (SettingsPreview dialog = new SettingsPreview())
                    dialog.ShowDialog(this);
            };
            layout.Controls.Add(settings, 0, 4);
            return sidebar;
        }

        private void ShowPage(string page)
        {
            _activePage = page;
            _pageHost.SuspendLayout();
            _pageHost.Controls.Clear();
            Control content;
            switch (page)
            {
                case "Game Monitor": content = BuildMonitorPage(); break;
                case "Teach": content = BuildPracticePage(false); break;
                case "Imitate": content = BuildPracticePage(true); break;
                case "AI assist": content = BuildAiPage(); break;
                case "Learning data": content = BuildLearningPage(); break;
                default: content = BuildHomePage(); page = "Home"; _activePage = page; break;
            }
            content.Dock = DockStyle.Fill;
            _pageHost.Controls.Add(content);
            string[] routes = { "Home", "Game Monitor", "Teach", "Imitate", "AI assist", "Learning data" };
            for (int i = 0; i < _navigation.Length; i++)
            {
                bool active = routes[i] == page;
                _navigation[i].BackColor = active ? Palette.CyanDark : Palette.Surface;
                _navigation[i].ForeColor = active ? Palette.Cyan : Palette.Text;
                _navigation[i].FlatAppearance.BorderColor = active ? Palette.Cyan : Palette.Border;
            }
            _globalStatus.Text = "UI ONLY  /  " + page + "  /  Product actions disabled; navigation is available";
            _pageHost.ResumeLayout(true);
        }

        private Control BuildHomePage()
        {
            TableLayoutPanel page = PageFrame("Home", "Project overview and local previews");
            TableLayoutPanel body = new TableLayoutPanel();
            body.Dock = DockStyle.Fill;
            body.ColumnCount = 3;
            body.RowCount = 1;
            body.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 188F));
            body.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            body.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 300F));
            page.Controls.Add(body, 0, 1);

            Panel sections = CardPanel();
            sections.Padding = new Padding(12);
            Label sectionLabel = MakeLabel("HOME", 8F, Palette.Muted, FontStyle.Bold);
            sectionLabel.Dock = DockStyle.Top;
            sectionLabel.Height = 24;
            sections.Controls.Add(sectionLabel);
            FlowLayoutPanel sectionButtons = new FlowLayoutPanel();
            sectionButtons.Dock = DockStyle.Top;
            sectionButtons.FlowDirection = FlowDirection.TopDown;
            sectionButtons.WrapContents = false;
            string[] sectionNames = { "Overview", "Learning and AI", "Safety and scope" };
            for (int i = 0; i < sectionNames.Length; i++)
            {
                string selected = sectionNames[i];
                Button button = MakeButton(selected, true, false);
                button.Width = 158;
                button.Height = 38;
                button.Margin = new Padding(0, 2, 0, 3);
                button.Click += delegate { _homeSection = selected; ShowPage("Home"); };
                sectionButtons.Controls.Add(button);
            }
            sections.Controls.Add(sectionButtons);
            body.Controls.Add(sections, 0, 0);

            Panel center = CardPanel();
            center.Padding = new Padding(24);
            TableLayoutPanel centerLayout = new TableLayoutPanel();
            centerLayout.Dock = DockStyle.Fill;
            centerLayout.ColumnCount = 1;
            centerLayout.RowCount = 5;
            centerLayout.RowStyles.Add(new RowStyle(SizeType.Absolute, 54F));
            centerLayout.RowStyles.Add(new RowStyle(SizeType.Absolute, 72F));
            centerLayout.RowStyles.Add(new RowStyle(SizeType.Absolute, 62F));
            centerLayout.RowStyles.Add(new RowStyle(SizeType.Absolute, 62F));
            centerLayout.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            center.Controls.Add(centerLayout);
            Label welcome = MakeLabel("Welcome to ShadowPlayer", 22F, Palette.Text, FontStyle.Bold);
            centerLayout.Controls.Add(welcome, 0, 0);
            Label sectionHeading = MakeLabel(_homeSection, 13F, Palette.Cyan, FontStyle.Bold);
            centerLayout.Controls.Add(sectionHeading, 0, 1);
            string text = _homeSection == "Learning and AI"
                ? "Local Signal Catch demonstrations and reviewed AI assistance are shown as a product preview. External-game training and AI takeover are not included."
                : _homeSection == "Safety and scope"
                    ? "A future monitor would require explicit scope selection. This UI-only build cannot enumerate windows, capture pixels, or send input."
                    : "A local-first player workspace for reviewing authorized views, learning examples, and optional AI assistance.";
            Label copy = MakeLabel(text, 10F, Palette.Muted, FontStyle.Regular);
            copy.MaximumSize = new Size(720, 80);
            centerLayout.Controls.Add(copy, 0, 2);
            Button monitorLink = MakeButton("Open Game Monitor  →", true, true);
            monitorLink.Width = 206;
            monitorLink.Height = 42;
            monitorLink.Click += delegate { ShowPage("Game Monitor"); };
            centerLayout.Controls.Add(monitorLink, 0, 3);
            Panel capability = CardPanel();
            capability.Padding = new Padding(14);
            capability.Controls.Add(MakeLabel("LOCAL PREVIEW", 8.5F, Palette.Cyan, FontStyle.Bold));
            Label capabilityCopy = MakeLabel("Six-page desktop navigation only. No product service is connected.", 9F, Palette.Muted, FontStyle.Regular);
            capabilityCopy.Dock = DockStyle.Bottom;
            capabilityCopy.Height = 34;
            capability.Controls.Add(capabilityCopy);
            centerLayout.Controls.Add(capability, 0, 4);
            body.Controls.Add(center, 1, 0);

            Panel right = CardPanel();
            right.Padding = new Padding(16);
            FlowLayoutPanel rightFlow = VerticalFlow();
            rightFlow.Dock = DockStyle.Fill;
            right.Controls.Add(rightFlow);
            rightFlow.Controls.Add(MakeLabel("QUICK LINKS", 9F, Palette.Cyan, FontStyle.Bold));
            AddDisabled(rightFlow, "User guide  ↗", 246);
            AddDisabled(rightFlow, "Discord  ↗", 246);
            AddDisabled(rightFlow, "Report an issue  ↗", 246);
            AddGap(rightFlow, 14);
            rightFlow.Controls.Add(MakeLabel("REPOSITORY", 9F, Palette.Cyan, FontStyle.Bold));
            AddDisabled(rightFlow, "Check update  ↗", 246);
            AddDisabled(rightFlow, "Star it on GitHub  ↗", 246);
            Label noAction = MakeLabel("No browser, update, or GitHub action is connected.", 8.5F, Palette.Muted, FontStyle.Regular);
            noAction.MaximumSize = new Size(250, 54);
            rightFlow.Controls.Add(noAction);
            body.Controls.Add(right, 2, 0);

            Panel footer = CardPanel();
            footer.Height = 44;
            FlowLayoutPanel footerFlow = new FlowLayoutPanel();
            footerFlow.Dock = DockStyle.Fill;
            footerFlow.Padding = new Padding(8, 3, 8, 0);
            footerFlow.Controls.Add(MakeLabel("Terms and policies", 8.5F, Palette.Muted, FontStyle.Bold));
            foreach (string link in new string[] { "Terms", "Privacy", "Cookies", "Disclaimer", "Copyright", "Community", "Accessibility" })
                AddDisabled(footerFlow, link, 90);
            footer.Controls.Add(footerFlow);
            page.Controls.Add(footer, 0, 2);
            page.RowStyles[2] = new RowStyle(SizeType.Absolute, 48F);
            return page;
        }

        private Control BuildMonitorPage()
        {
            TableLayoutPanel page = PageFrame("Game Monitor", "Selected-window observation · UI-only preview");
            TableLayoutPanel columns = new TableLayoutPanel();
            columns.Dock = DockStyle.Fill;
            columns.ColumnCount = 3;
            columns.RowCount = 1;
            columns.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 254F));
            columns.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100F));
            columns.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 290F));
            page.Controls.Add(columns, 0, 1);

            FlowLayoutPanel left = VerticalFlow();
            left.Dock = DockStyle.Fill;
            left.Controls.Add(MakeLabel("AUTHORIZED WINDOW", 8.5F, Palette.Cyan, FontStyle.Bold));
            ComboBox target = new ComboBox();
            target.DropDownStyle = ComboBoxStyle.DropDownList;
            target.Items.Add("No window connected");
            target.SelectedIndex = 0;
            target.Enabled = false;
            target.Width = 224;
            left.Controls.Add(target);
            AddDisabled(left, "Refresh list", 224);
            AddDisabled(left, "Allow selected window", 224);
            left.Controls.Add(MakeLabel("Capture and authorization are unavailable in this preview.", 8F, Palette.Muted, FontStyle.Regular));
            AddGap(left, 12);
            left.Controls.Add(MakeLabel("INPUT SOURCES", 8.5F, Palette.Cyan, FontStyle.Bold));
            foreach (string source in new string[] { "Keyboard", "Mouse", "Controller" })
            {
                CheckBox checkbox = new CheckBox();
                checkbox.Text = source;
                checkbox.Checked = false;
                checkbox.Enabled = false;
                checkbox.ForeColor = Palette.Disabled;
                checkbox.BackColor = Palette.Sidebar;
                left.Controls.Add(checkbox);
            }
            left.Controls.Add(MakeLabel("Input capture is not implemented.", 8F, Palette.Muted, FontStyle.Regular));
            columns.Controls.Add(CardWrap(left), 0, 0);

            TableLayoutPanel center = new TableLayoutPanel();
            center.Dock = DockStyle.Fill;
            center.ColumnCount = 1;
            center.RowCount = 5;
            center.RowStyles.Add(new RowStyle(SizeType.Absolute, 34F));
            center.RowStyles.Add(new RowStyle(SizeType.Absolute, 46F));
            center.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            center.RowStyles.Add(new RowStyle(SizeType.Absolute, 64F));
            center.RowStyles.Add(new RowStyle(SizeType.Absolute, 46F));
            Label heading = MakeLabel("PREVIEW STOPPED", 9F, Palette.Gold, FontStyle.Bold);
            center.Controls.Add(heading, 0, 0);
            FlowLayoutPanel actions = new FlowLayoutPanel();
            actions.Dock = DockStyle.Fill;
            AddDisabled(actions, "Start preview", 120);
            AddDisabled(actions, "Pause", 80);
            AddDisabled(actions, "Stop and revoke", 130);
            center.Controls.Add(actions, 0, 1);
            Panel preview = CardPanel();
            preview.BackColor = Color.FromArgb(10, 15, 21);
            preview.Controls.Add(new PreviewPlaceholder());
            center.Controls.Add(preview, 0, 2);
            FlowLayoutPanel tools = new FlowLayoutPanel();
            tools.Dock = DockStyle.Fill;
            AddDisabled(tools, "Select 480×300 crop", 148);
            AddDisabled(tools, "Analyze Signal Catch", 164);
            AddDisabled(tools, "Load local learning ZIP", 174);
            center.Controls.Add(tools, 0, 3);
            center.Controls.Add(MakeLabel("No window selected. No capture or game input is possible.", 8.5F, Palette.Muted, FontStyle.Regular), 0, 4);
            columns.Controls.Add(CardWrap(center), 1, 0);

            FlowLayoutPanel right = VerticalFlow();
            right.Dock = DockStyle.Fill;
            right.Controls.Add(MakeLabel("CONTROL / LEARNING LOG", 8.5F, Palette.Cyan, FontStyle.Bold));
            right.Controls.Add(MakeLabel("This preview has no live event source.", 8F, Palette.Muted, FontStyle.Regular));
            Panel log = CardPanel();
            log.Height = 180;
            log.Controls.Add(MakeLabel("Waiting for local app data…", 9F, Palette.Muted, FontStyle.Regular));
            right.Controls.Add(log);
            right.Controls.Add(MakeLabel("LOCAL ANALYSIS", 8.5F, Palette.Cyan, FontStyle.Bold));
            right.Controls.Add(MakeLabel("No analysis available.", 8F, Palette.Muted, FontStyle.Regular));
            right.Controls.Add(MakeLabel("AI REVIEW", 8.5F, Palette.Cyan, FontStyle.Bold));
            right.Controls.Add(MakeLabel("AI model: not configured (offline by default)", 8F, Palette.Muted, FontStyle.Regular));
            AddDisabled(right, "Configure AI", 248);
            AddDisabled(right, "Review selected scope", 248);
            columns.Controls.Add(CardWrap(right), 2, 0);

            Panel export = CardPanel();
            FlowLayoutPanel exportFlow = new FlowLayoutPanel();
            exportFlow.Dock = DockStyle.Fill;
            exportFlow.Padding = new Padding(10, 5, 8, 0);
            exportFlow.Controls.Add(MakeLabel("EXPORT", 8.5F, Palette.Cyan, FontStyle.Bold));
            AddDisabled(exportFlow, "Learning data", 116);
            AddDisabled(exportFlow, "Model", 80);
            AddDisabled(exportFlow, "AI / operation log", 144);
            AddDisabled(exportFlow, "Export selected", 132);
            page.Controls.Add(export, 0, 2);
            page.RowStyles[2] = new RowStyle(SizeType.Absolute, 52F);
            export.Controls.Add(exportFlow);
            return page;
        }

        private Control BuildPracticePage(bool imitation)
        {
            string title = imitation ? "Imitate · Signal Catch" : "Teach · Signal Catch";
            string subtitle = imitation
                ? "Local imitation preview · no external game control"
                : "In-app practice preview · no real input recording";
            TableLayoutPanel page = PageFrame(title, subtitle);
            TableLayoutPanel content = new TableLayoutPanel();
            content.Dock = DockStyle.Fill;
            content.ColumnCount = 2;
            content.RowCount = 2;
            content.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 72F));
            content.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 28F));
            content.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            content.RowStyles.Add(new RowStyle(SizeType.Absolute, 58F));
            page.Controls.Add(content, 0, 1);

            Panel gameCard = CardPanel();
            gameCard.Padding = new Padding(16);
            SignalCatchPreview game = new SignalCatchPreview();
            game.Dock = DockStyle.Fill;
            gameCard.Controls.Add(game);
            content.Controls.Add(gameCard, 0, 0);

            FlowLayoutPanel side = VerticalFlow();
            side.Dock = DockStyle.Fill;
            side.Controls.Add(MakeLabel(imitation ? "MODEL STATUS" : "TEACH STATUS", 8.5F, Palette.Cyan, FontStyle.Bold));
            side.Controls.Add(MakeLabel(imitation ? "No model connected" : "No samples recorded", 13F, Palette.Text, FontStyle.Bold));
            side.Controls.Add(MakeLabel("This is a static Signal Catch illustration. No training or prediction runs.", 9F, Palette.Muted, FontStyle.Regular));
            AddGap(side, 12);
            AddDisabled(side, imitation ? "Start Imitate" : "Start Teach", 236);
            AddDisabled(side, "Stop and clear session", 236);
            AddDisabled(side, "Load learning package", 236);
            side.Controls.Add(MakeLabel("Only navigation is enabled in the Public Beta UI preview.", 8F, Palette.Muted, FontStyle.Regular));
            content.Controls.Add(CardWrap(side), 1, 0);

            Panel status = CardPanel();
            status.Padding = new Padding(12, 6, 12, 6);
            status.Controls.Add(MakeLabel("UI ONLY  ·  No canvas observer  ·  No keyboard or mouse events  ·  No model", 8.5F, Palette.Cyan, FontStyle.Bold));
            content.Controls.Add(status, 0, 1);
            return page;
        }

        private Control BuildAiPage()
        {
            TableLayoutPanel page = PageFrame("AI assist", "One-shot review preview · offline by default");
            FlowLayoutPanel content = VerticalFlow();
            content.Dock = DockStyle.Fill;
            Panel state = CardPanel();
            state.Height = 90;
            state.Padding = new Padding(18);
            state.Controls.Add(MakeLabel("AI model: not configured (offline by default)", 13F, Palette.Cyan, FontStyle.Bold));
            Label scope = MakeLabel("No selected scope. The UI-only build cannot authorize or capture a window.", 9F, Palette.Muted, FontStyle.Regular);
            scope.Location = new Point(18, 48);
            scope.Size = new Size(980, 24);
            state.Controls.Add(scope);
            content.Controls.Add(state);
            FlowLayoutPanel buttons = new FlowLayoutPanel();
            buttons.Height = 48;
            AddDisabled(buttons, "Configure AI", 142);
            AddDisabled(buttons, "Review selected scope", 176);
            AddDisabled(buttons, "Accept training label", 166);
            AddDisabled(buttons, "Reject suggestion", 152);
            content.Controls.Add(buttons);
            Panel response = CardPanel();
            response.Dock = DockStyle.Fill;
            response.Padding = new Padding(16);
            response.Controls.Add(MakeLabel("AI RESPONSE / REVIEW STATE", 8.5F, Palette.Cyan, FontStyle.Bold));
            Label noResult = MakeLabel("No AI result. No provider, credentials, network request, OCR, or image inspection is connected.", 9F, Palette.Muted, FontStyle.Regular);
            noResult.Location = new Point(16, 44);
            noResult.Size = new Size(1050, 42);
            response.Controls.Add(noResult);
            content.Controls.Add(response);
            page.Controls.Add(content, 0, 1);
            return page;
        }

        private Control BuildLearningPage()
        {
            TableLayoutPanel page = PageFrame("Learning data", "Local workspace preview · no files are opened or changed");
            TableLayoutPanel content = new TableLayoutPanel();
            content.Dock = DockStyle.Fill;
            content.ColumnCount = 1;
            content.RowCount = 3;
            content.RowStyles.Add(new RowStyle(SizeType.Absolute, 140F));
            content.RowStyles.Add(new RowStyle(SizeType.Absolute, 48F));
            content.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            page.Controls.Add(content, 0, 1);

            Panel summary = CardPanel();
            summary.Padding = new Padding(16);
            summary.Controls.Add(MakeLabel("CURRENT LOCAL DEMONSTRATION", 8.5F, Palette.Cyan, FontStyle.Bold));
            Label empty = MakeLabel("No data connected  ·  model unavailable  ·  UI-only preview", 14F, Palette.Text, FontStyle.Bold);
            empty.Location = new Point(16, 42);
            empty.Size = new Size(1000, 28);
            summary.Controls.Add(empty);
            Label privacy = MakeLabel("Learning ZIP loading, editing, saving and export are disabled. No real files or player data are accessed.", 8.5F, Palette.Muted, FontStyle.Regular);
            privacy.Location = new Point(16, 82);
            privacy.Size = new Size(1100, 28);
            summary.Controls.Add(privacy);
            content.Controls.Add(summary, 0, 0);

            FlowLayoutPanel actions = new FlowLayoutPanel();
            actions.Dock = DockStyle.Fill;
            AddDisabled(actions, "Load local learning ZIP", 178);
            AddDisabled(actions, "Export selected", 140);
            AddDisabled(actions, "Add game folder", 132);
            AddDisabled(actions, "Refresh", 92);
            content.Controls.Add(actions, 0, 1);

            TableLayoutPanel workspace = new TableLayoutPanel();
            workspace.Dock = DockStyle.Fill;
            workspace.ColumnCount = 2;
            workspace.RowCount = 1;
            workspace.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 42F));
            workspace.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 58F));
            Panel tree = CardPanel();
            tree.Padding = new Padding(14);
            tree.Controls.Add(MakeLabel("GAME / FOLDER / FILE", 8.5F, Palette.Cyan, FontStyle.Bold));
            Label noRoot = MakeLabel("No workspace root selected", 10F, Palette.Muted, FontStyle.Regular);
            noRoot.Location = new Point(14, 50);
            noRoot.Size = new Size(380, 26);
            tree.Controls.Add(noRoot);
            Panel editor = CardPanel();
            editor.Padding = new Padding(14);
            editor.Controls.Add(MakeLabel("JSON / JSONL EDITOR", 8.5F, Palette.Cyan, FontStyle.Bold));
            Label noFile = MakeLabel("Open a file from an explicitly selected root. File actions are disabled in this preview.", 9F, Palette.Muted, FontStyle.Regular);
            noFile.Location = new Point(14, 50);
            noFile.Size = new Size(680, 46);
            editor.Controls.Add(noFile);
            workspace.Controls.Add(tree, 0, 0);
            workspace.Controls.Add(editor, 1, 0);
            content.Controls.Add(workspace, 0, 2);
            return page;
        }

        private static TableLayoutPanel PageFrame(string title, string subtitle)
        {
            TableLayoutPanel page = new TableLayoutPanel();
            page.Dock = DockStyle.Fill;
            page.Margin = Padding.Empty;
            page.ColumnCount = 1;
            page.RowCount = 3;
            page.RowStyles.Add(new RowStyle(SizeType.Absolute, 86F));
            page.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            page.RowStyles.Add(new RowStyle(SizeType.Absolute, 8F));
            Panel header = CardPanel();
            header.Padding = new Padding(18, 10, 16, 8);
            Label heading = MakeLabel(title, 18F, Palette.Text, FontStyle.Bold);
            heading.Location = new Point(18, 10);
            heading.Size = new Size(920, 32);
            header.Controls.Add(heading);
            Label description = MakeLabel(subtitle, 8.5F, Palette.Muted, FontStyle.Regular);
            description.Location = new Point(20, 49);
            description.Size = new Size(1100, 20);
            header.Controls.Add(description);
            page.Controls.Add(header, 0, 0);
            return page;
        }

        private static Panel CardWrap(Control content)
        {
            Panel card = CardPanel();
            card.Padding = new Padding(12);
            content.Margin = Padding.Empty;
            card.Controls.Add(content);
            return card;
        }

        private static Panel CardPanel()
        {
            Panel panel = new Panel();
            panel.BackColor = Palette.Surface;
            panel.BorderStyle = BorderStyle.FixedSingle;
            panel.Margin = new Padding(4);
            return panel;
        }

        private static FlowLayoutPanel VerticalFlow()
        {
            FlowLayoutPanel flow = new FlowLayoutPanel();
            flow.FlowDirection = FlowDirection.TopDown;
            flow.WrapContents = false;
            flow.AutoScroll = true;
            flow.BackColor = Palette.Surface;
            flow.Padding = new Padding(6);
            return flow;
        }

        private static Label MakeLabel(string text, float size, Color color, FontStyle style)
        {
            Label label = new Label();
            label.Text = text;
            label.ForeColor = color;
            label.BackColor = Color.Transparent;
            label.Font = new Font("Segoe UI", size, style, GraphicsUnit.Point);
            label.AutoSize = true;
            return label;
        }

        private static Button MakeButton(string text, bool enabled, bool accent)
        {
            Button button = new Button();
            button.Text = text;
            button.Enabled = enabled;
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderSize = 1;
            button.FlatAppearance.BorderColor = accent ? Palette.Cyan : Palette.Border;
            button.BackColor = enabled && accent ? Palette.CyanDark : Palette.Surface;
            button.ForeColor = enabled ? (accent ? Palette.Cyan : Palette.Text) : Palette.Disabled;
            button.Font = new Font("Segoe UI", 8.5F, FontStyle.Bold, GraphicsUnit.Point);
            button.Cursor = enabled ? Cursors.Hand : Cursors.Default;
            button.Margin = new Padding(3);
            return button;
        }

        private static void AddDisabled(FlowLayoutPanel flow, string text, int width)
        {
            Button button = MakeButton(text, false, false);
            button.Width = width;
            button.Height = 36;
            flow.Controls.Add(button);
        }

        private static void AddGap(FlowLayoutPanel flow, int height)
        {
            Panel gap = new Panel();
            gap.Size = new Size(12, height);
            flow.Controls.Add(gap);
        }
    }

    internal sealed class PreviewPlaceholder : Control
    {
        internal PreviewPlaceholder()
        {
            Dock = DockStyle.Fill;
            BackColor = Color.FromArgb(8, 13, 19);
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.ResizeRedraw | ControlStyles.UserPaint, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (Pen grid = new Pen(Color.FromArgb(24, 42, 53), 1F))
            {
                for (int x = 24; x < Width; x += 40) g.DrawLine(grid, x, 0, x, Height);
                for (int y = 24; y < Height; y += 40) g.DrawLine(grid, 0, y, Width, y);
            }
            using (Pen edge = new Pen(Palette.Border, 1F))
                g.DrawRectangle(edge, 0, 0, Math.Max(1, Width - 1), Math.Max(1, Height - 1));
            string banner = "UI ONLY  ·  NO WINDOW CONNECTED";
            using (Font font = new Font("Segoe UI", 11F, FontStyle.Bold))
            using (SolidBrush brush = new SolidBrush(Palette.Cyan))
            {
                SizeF size = g.MeasureString(banner, font);
                g.DrawString(banner, font, brush, (Width - size.Width) / 2F, (Height - size.Height) / 2F - 8F);
            }
            string detail = "Preview surface is intentionally inactive";
            using (Font font = new Font("Segoe UI", 8.5F, FontStyle.Regular))
            using (SolidBrush brush = new SolidBrush(Palette.Muted))
            {
                SizeF size = g.MeasureString(detail, font);
                g.DrawString(detail, font, brush, (Width - size.Width) / 2F, Height / 2F + 15F);
            }
        }
    }

    internal sealed class SignalCatchPreview : Control
    {
        internal SignalCatchPreview()
        {
            BackColor = Color.FromArgb(8, 15, 23);
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.ResizeRedraw | ControlStyles.UserPaint, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            int inset = 20;
            Rectangle area = new Rectangle(inset, inset, Math.Max(1, Width - inset * 2), Math.Max(1, Height - inset * 2));
            using (Pen grid = new Pen(Color.FromArgb(24, 43, 56), 1F))
            {
                for (int x = area.Left; x < area.Right; x += 40) g.DrawLine(grid, x, area.Top, x, area.Bottom);
                for (int y = area.Top; y < area.Bottom; y += 40) g.DrawLine(grid, area.Left, y, area.Right, y);
            }
            using (Pen boundary = new Pen(Palette.Border, 1F))
                g.DrawRectangle(boundary, area);
            float paddleX = area.Left + area.Width * .52F;
            float paddleY = area.Top + area.Height * .82F;
            using (SolidBrush paddle = new SolidBrush(Palette.Cyan))
                g.FillRectangle(paddle, paddleX - 34F, paddleY, 68F, 10F);
            using (SolidBrush signal = new SolidBrush(Palette.Gold))
                g.FillEllipse(signal, area.Left + area.Width * .32F, area.Top + area.Height * .43F, 18F, 18F);
            using (Font font = new Font("Segoe UI", 8.5F, FontStyle.Bold))
            using (SolidBrush brush = new SolidBrush(Palette.Muted))
                g.DrawString("STATIC SIGNAL CATCH ILLUSTRATION  /  NO GAME LOOP", font, brush, area.Left + 8F, area.Bottom - 24F);
        }
    }

    internal sealed class SettingsPreview : Form
    {
        internal SettingsPreview()
        {
            Text = "ShadowPlayer settings · UI only";
            StartPosition = FormStartPosition.CenterParent;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            ShowInTaskbar = false;
            ClientSize = new Size(520, 308);
            BackColor = Palette.Background;
            ForeColor = Palette.Text;
            Font = new Font("Segoe UI", 9F, FontStyle.Regular, GraphicsUnit.Point);

            Label heading = new Label();
            heading.Text = "HOME RIGHT PANEL";
            heading.Location = new Point(18, 18);
            heading.Size = new Size(470, 24);
            heading.ForeColor = Palette.Cyan;
            heading.Font = new Font("Segoe UI", 9F, FontStyle.Bold);
            Controls.Add(heading);

            RadioButton quick = new RadioButton();
            quick.Text = "Quick links — guide, Discord, and issue reporting";
            quick.Checked = true;
            quick.Enabled = false;
            quick.Location = new Point(20, 56);
            quick.Size = new Size(472, 28);
            quick.ForeColor = Palette.Disabled;
            Controls.Add(quick);

            RadioButton recent = new RadioButton();
            recent.Text = "Recent learning projects — local ZIP shortcuts";
            recent.Enabled = false;
            recent.Location = new Point(20, 90);
            recent.Size = new Size(472, 28);
            recent.ForeColor = Palette.Disabled;
            Controls.Add(recent);

            CheckBox consent = new CheckBox();
            consent.Text = "Save this preference and recent ZIP metadata on this device";
            consent.Enabled = false;
            consent.Location = new Point(20, 136);
            consent.Size = new Size(472, 26);
            consent.ForeColor = Palette.Disabled;
            Controls.Add(consent);

            Label note = new Label();
            note.Text = "Settings are shown for layout review only. This preview does not read, save, or change user preferences.";
            note.Location = new Point(20, 174);
            note.Size = new Size(472, 56);
            note.ForeColor = Palette.Muted;
            Controls.Add(note);

            Button close = new Button();
            close.Text = "Close";
            close.DialogResult = DialogResult.Cancel;
            close.FlatStyle = FlatStyle.Flat;
            close.FlatAppearance.BorderColor = Palette.Cyan;
            close.BackColor = Palette.CyanDark;
            close.ForeColor = Palette.Cyan;
            close.Location = new Point(392, 250);
            close.Size = new Size(100, 36);
            Controls.Add(close);
            CancelButton = close;
        }
    }
}
