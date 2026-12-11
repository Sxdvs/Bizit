<?php
if (!isset($page)) { http_response_code(404); exit; }
require __DIR__.'/core.php';
$pages=['index'=>'Главная','dashboard'=>'Личный кабинет','crm'=>'CRM','project'=>'Карточка проекта','diagnosis'=>'Диагностика','pilot'=>'Пилот','learn'=>'Обучение','funnel'=>'Воронка для ЛПР','match'=>'Подбор исполнителя','talent'=>'Молодые специалисты','profile'=>'Мой профиль','login'=>'Вход'];
$icons=['dashboard'=>'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z','crm'=>'M3 4h18v16H3z M8 4v16 M15 4v16 M3 9h5 M8 13h7 M15 8h6','diagnosis'=>'M4 5h16v13H9l-5 4V5Z M8 10h8 M8 14h5','pilot'=>'M12 3 21 7v5c0 5-4 8-9 10-5-2-9-5-9-10V7l9-4Z M8 12l3 3 5-5','learn'=>'M3 5c4-1 6 0 9 2 3-2 5-3 9-2v14c-4-1-6 0-9 2-3-2-5-3-9-2V5Z M12 7v14','funnel'=>'M3 4h18l-7 8v7l-4 2v-9L3 4Z M6 7h12','match'=>'M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z M16 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z M2 20v-3c0-3 3-4 6-4s6 1 6 4v3 M15 14c4 0 7 1 7 4v2','talent'=>'M12 3 2 8l10 5 10-5-10-5Z M6 10v6c3 3 9 3 12 0v-6 M22 8v8','profile'=>'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z M4 21v-2a8 8 0 0 1 16 0v2'];
$modules = [
    'diagnosis' => 'Сформулируйте задачу, задайте KPI и бюджет.',
    'pilot' => 'Согласуйте пилот и оцените его результат.',
    'learn' => 'Подготовьте данные и измерьте результат.',
    'funnel' => 'Посчитайте конверсию от посещения до пилота.',
    'match' => 'Сравните исполнителей по опыту и завершённым пилотам.',
    'talent' => 'Выполняйте микрозадачи и отмечайте прогресс.',
];
function icon(string $k):string{global $icons;return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'.e($icons[$k]??'M4 4h16v16H4z').'"/></svg>';}
function linkbtn(string $url,string $label,string $style='gold'):string{return '<a class="btn '.e($style).'" href="'.e($url).'">'.e($label).'</a>';}
function formStart(string $act,string $ret,?int $id=null,string $class='fields'):string{return '<form method="post" class="'.e($class).'">'.csrf().hid('action',$act).hid('return',$ret).($id?hid('id',$id):'');}
function actionBtn(string $act,string $ret,int $id,string $label,string $style='gold',array $extra=[]):string{$s=formStart($act,$ret,$id,'plainform');foreach($extra as $k=>$v)$s.=hid($k,$v);return $s.'<button class="btn '.e($style).'" type="submit">'.e($label).'</button></form>';}
function field(string $label,string $name,string $value='',string $type='text',string $attrs='required'):string{return '<label>'.e($label).'<input type="'.e($type).'" name="'.e($name).'" value="'.e($value).'" '.$attrs.'></label>';}
function selectField(string $label,string $name,array $options,string $selected=''):string{$s='<label>'.e($label).'<select name="'.e($name).'">';foreach($options as $v)$s.='<option'.($v===$selected?' selected':'').'>'.e($v).'</option>';return $s.'</select></label>';}
function stageTag(string $s):string{return '<span class="stage '.e($s).'">'.e(stageName($s)).'</span>';}
function head(string $title,string $desc='',string $action=''):void{echo '<div class="pagehead"><div><h1>'.e($title).'</h1>'.($desc !== '' ? '<p>'.e($desc).'</p>' : '').'</div>'.$action.'</div>';}
function userName(?int $id):string{global $D;return $id?($D['users'][$id]['company']??'Пользователь'):'Не назначен';}
function selectProject():?array{global $P,$page; $id=(int)($_GET['id']??0);$p=null;foreach($P as $x)if($x['id']===$id)$p=$x;if(!$id&&$P)$p=$P[0];echo '<div class="sheet"><form method="get" class="selectproject"><label for="pr">Проект</label><select name="id" id="pr" data-project><option value="0">Выберите проект</option>';foreach($P as $x)echo '<option value="'.$x['id'].'"'.($p&&$p['id']===$x['id']?' selected':'').'>#'.$x['id'].', '.e($x['title']).'</option>';echo '</select><button class="btn ghost mini">Открыть</button>';if($p)echo ' '.linkbtn(projectLink($p['id']),'Карточка','ghost');echo '</form></div>';if(!$p)echo '<div class="sheet"><p>Нет доступного проекта.</p>'.linkbtn('crm.php','К списку проектов','ghost').'</div>';return $p;}
function metrics(array $P):void{$m=[['Всего проектов',count($P),'В вашей зоне доступа'],['Активные пилоты',count(array_filter($P,fn($p)=>in_array($p['stage'],['pilot','review','rejected']))),'Пилоты и приёмка'],['Принято',count(array_filter($P,fn($p)=>$p['stage']==='accepted')),'Подтверждённые демо-кейсы'],['Объём заявок',money(array_sum(array_column($P,'budget'))),'Условный бюджет']];echo '<div class="metricgrid">';foreach($m as [$a,$b,$c])echo '<div class="metric"><small>'.e($a).'</small><strong>'.e($b).'</strong><span>'.e($c).'</span></div>';echo '</div>';}
function projectTable(array $rows):void{echo '<div class="tablewrap"><table><thead><tr><th>Проект</th><th>Этап</th><th>Исполнитель</th><th>Бюджет</th></tr></thead><tbody>';foreach($rows as $p)echo '<tr><td><a href="'.projectLink($p['id']).'">'.e($p['title']).'</a><br><span class="muted">#'.$p['id'].', '.e($p['industry']).'</span></td><td>'.stageTag($p['stage']).'</td><td>'.e(userName($p['executor'])).'</td><td>'.money($p['budget']).'</td></tr>';if(!$rows)echo '<tr><td colspan="4">Нет проектов</td></tr>';echo '</tbody></table></div>';}
if(!in_array($page,['index','login'])&&!$U){flash('Войдите, чтобы открыть рабочее пространство.');go('login.php');}if($page==='login'&&$U)go('dashboard.php');
header('Content-Type: text/html; charset=UTF-8');header('X-Content-Type-Options: nosniff');header('Referrer-Policy: same-origin');header('Cache-Control: no-store');
?><!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title><?=e($pages[$page])?> | BizIT Solutions</title><link rel="stylesheet" href="assets/base.css"><link rel="stylesheet" href="assets/portal.css"><script src="assets/portal.js" defer></script></head><body><header class="nav">
    <div class="wrap navin">
        <a class="brand" href="index.php"><img src="assets/logo.svg" alt="BizIT Solutions"></a>
        <nav class="navlinks" aria-label="Основная навигация">
            <a href="index.php">Главная</a>
            <a href="index.php#modules">Инструменты</a>
            <?php if ($U): ?>
                <a href="crm.php">CRM</a>
                <a href="profile.php">Профиль</a>
            <?php endif; ?>
        </nav>
        <div class="identity">
            <?php if ($U): ?>
                <?php if ($page !== 'index'): ?>
                    <button class="btn ghost mobilemenu" data-menu aria-controls="sidebar" aria-expanded="false">Меню</button>
                <?php endif; ?>
                <?=linkbtn('dashboard.php', 'Кабинет', 'ghost')?>
                <?=formStart('logout', 'index.php', null, 'plainform')?>
                    <button class="btn mini" type="submit">Выйти</button>
                </form>
            <?php else: ?>
                <?=linkbtn('login.php', 'Личный кабинет')?>
            <?php endif; ?>
        </div>
    </div>
</header>
<?php if($page==='index'):?>
<main class="landing">
    <section class="hero">
        <div class="wrap hero-grid">
            <div>
                <h1>Проекты для бизнеса и ИТ</h1>
                <p>Создайте заявку, выберите исполнителя и проверьте результат пилота.</p>
                <?php if ($U && $U['role'] !== 'business'): ?>
                    <?=linkbtn('crm.php', 'Открыть CRM')?>
                <?php else: ?>
                    <?=linkbtn('diagnosis.php', 'Создать заявку')?>
                <?php endif; ?>
            </div>
            <div class="hero-art" aria-hidden="true">
                <div class="orbit"></div>
                <img src="assets/hourglass.svg" alt="">
            </div>
        </div>
    </section>
    <section class="section" id="modules">
        <div class="wrap">
            <h2 class="section-title">Инструменты</h2>
            <div class="tiles">
                <?php foreach ($modules as $key => $description): ?>
                    <a class="tile" href="<?=e($key)?>.php">
                        <span class="tileicon"><?=icon($key)?></span>
                        <h3><?=e($pages[$key])?></h3>
                        <p><?=e($description)?></p>
                    </a>
                <?php endforeach; ?>
            </div>
        </div>
    </section>
</main>
<?php elseif($page==='login'):?>
<main class="auth">
    <div class="sheet">
        <h1>Личный кабинет</h1>
        <?php if (isset($_SESSION['flash'])): $f = $_SESSION['flash']; unset($_SESSION['flash']); ?>
            <div class="flash <?=$f['error'] ? 'error' : ''?>"><?=e($f['text'])?></div>
        <?php endif; ?>
        <?=formStart('login', 'login.php')?>
            <?=field('Электронная почта', 'email', '', 'email', 'required autocomplete="username"')?>
            <?=field('Пароль', 'password', '', 'password', 'required autocomplete="current-password"')?>
            <button class="btn gold" type="submit">Войти</button>
        </form>
        <div class="demoaccount">
            <h2>Демо-вход</h2>
            <?php foreach (['business' => 'Анна Волкова (заказчик)', 'it' => 'Максим Орлов (исполнитель)', 'operator' => 'Мария Соколова (оператор)'] as $role => $label): ?>
                <?=formStart('demo', 'login.php', null, 'plainform')?>
                    <?=hid('role', $role)?>
                    <button class="btn ghost" type="submit"><?=e($label)?></button>
                </form>
            <?php endforeach; ?>
        </div>
    </div>
    <div class="sheet">
        <h2>Регистрация</h2>
        <?=formStart('register', 'login.php')?>
            <?=field('Имя', 'name')?>
            <?=field('Организация', 'company')?>
            <?=field('Электронная почта', 'email', '', 'email')?>
            <?=field('Пароль (от 10 символов)', 'password', '', 'password', 'required minlength="10" autocomplete="new-password"')?>
            <label>Роль<select name="role"><option value="business">Заказчик</option><option value="it">Исполнитель</option></select></label>
            <button class="btn" type="submit">Создать кабинет</button>
        </form>
        <p class="formnote">Для демо используйте тестовые данные.</p>
    </div>
</main>
<?php else:?>
<div class="layout"><aside class="sidebar" id="sidebar"><div class="sideuser"><div class="avatar"><?=e(preg_match('/^./u',$U['name'],$m)?$m[0]:'Б')?></div><div><b><?=e($U['name'])?></b><span><?=e(roleName($U['role']))?></span></div></div><small>Управление</small><?php foreach(['dashboard','crm','profile'] as $k):?><a class="<?=$page===$k||($page==='project'&&$k==='crm')?'active':''?>" href="<?=$k?>.php"><?=icon($k)?><?=e($pages[$k])?></a><?php endforeach;?><small>Модули платформы</small><?php foreach($modules as $k=>$v):?><a class="<?=$page===$k?'active':''?>" href="<?=$k?>.php"><?=icon($k)?><?=e($pages[$k])?></a><?php endforeach;?></aside><main class="content"><div class="breadcrumb"><a href="dashboard.php">Кабинет</a> / <?=e($pages[$page])?></div><?php if(isset($_SESSION['flash'])):$f=$_SESSION['flash'];unset($_SESSION['flash']);?><div class="flash <?=$f['error']?'error':''?>"><?=e($f['text'])?></div><?php endif;?>
<?php if($page==='dashboard'){head('Личный кабинет',$U['name'].' ('.roleName($U['role']).')',$U['role']==='business'?linkbtn('diagnosis.php','Новая заявка'):linkbtn('crm.php','Открыть CRM'));metrics($P);?>
<div class="twocol"><section class="sheet"><h2>Последние проекты</h2><?php projectTable(array_slice(array_reverse($P),0,5));?><div style="margin-top:16px"><?=linkbtn('crm.php','Все проекты','ghost')?></div></section><section class="sheet"><h2>Быстрый доступ</h2><?php $next=['business'=>['diagnosis'=>'Сформировать заявку','match'=>'Выбрать исполнителя','pilot'=>'Принять результаты пилота'],'it'=>['crm'=>'Открыть назначенные проекты','pilot'=>'Передать фактический KPI','talent'=>'Выполнить микрозадачи'],'operator'=>['crm'=>'Контролировать этапы проектов','funnel'=>'Посмотреть воронку','talent'=>'Проверить микропроекты']];foreach($next[$U['role']] as $k=>$n):?><a class="taskline" href="<?=$k?>.php"><span><?=e($n)?></span></a><?php endforeach;?></section></div>
<?php }elseif($page==='crm'){head('CRM','', $U['role']==='business'?linkbtn('diagnosis.php','Новая заявка'):'');metrics($P);$q=trim((string)($_GET['q']??''));$filter=(string)($_GET['stage']??'');$rows=array_values(array_filter($P,fn($p)=>(!$filter||$p['stage']===$filter)&&(!$q||preg_match('/'.preg_quote($q,'/').'/iu',$p['title'].' '.$p['industry'].' '.$p['id'])===1)));?>
<div class="sheet"><form class="filters" method="get"><input name="q" placeholder="Поиск по названию, отрасли, номеру" value="<?=e($q)?>"><select name="stage"><option value="">Все этапы</option><?php foreach($stages as $s):?><option value="<?=$s?>" <?=$filter===$s?'selected':''?>><?=e(stageName($s))?></option><?php endforeach;?></select><button class="btn">Фильтр</button><a class="btn ghost" href="crm.php">Сбросить</a></form><h2>Воронка проектов</h2><div class="board"><?php foreach($stages as $s):$lane=array_filter($rows,fn($p)=>$p['stage']===$s);?><div class="lane"><div class="lanehead"><span><?=e(stageName($s))?></span><span><?=count($lane)?></span></div><?php foreach($lane as $p):?><a class="deal" href="<?=projectLink($p['id'])?>"><small>#<?=$p['id']?>, <?=e($p['industry'])?></small><strong><?=e($p['title'])?></strong><small><?=e(userName($p['executor']))?></small><b><?=money($p['budget'])?></b></a><?php endforeach;if(!$lane):?><div class="muted">Нет заявок</div><?php endif;?></div><?php endforeach;?></div></div><div class="sheet"><h2>Реестр заявок</h2><?php projectTable($rows);?></div>
<?php }elseif($page==='project'){$id=(int)($_GET['id']??0);$p=null;foreach($P as $x)if($x['id']===$id)$p=$x;if(!$p){http_response_code(404);head('Проект недоступен','У вас нет доступа к этой карточке или проект не существует.');echo linkbtn('crm.php','К CRM');}else{head($p['title'], '#'.$p['id'].', '.$p['industry'].', '.$p['date'],linkbtn('crm.php','Все проекты','ghost'));$ret=projectLink($id);?><div class="sheet"><div class="steps"><?php foreach($stages as $s):?><span class="<?=$s===$p['stage']?'now':''?>"><?=e(stageName($s))?></span><?php endforeach;?></div><div class="twocol"><div><h2>Задача бизнеса</h2><p><?=e($p['description'])?></p><p><b>Проблема:</b> <?=e($p['problem'])?></p><p><b>Заказчик:</b> <?=e(userName($p['owner']))?></p><p><b>Исполнитель:</b> <?=e(userName($p['executor']))?></p><div class="stat"><div><strong><?=e($p['baseline'])?></strong><small>исходный KPI</small></div><div><strong><?=e($p['target'])?></strong><small>целевой KPI</small></div><div><strong><?=money($p['budget'])?></strong><small>бюджет</small></div></div><p class="muted">Единица: <?=e($p['unit'])?></p></div><div class="panel"><h3>Следующий этап</h3><?=stageTag($p['stage'])?><p><?php $msg=['new'=>'Подберите исполнителя.','matched'=>'Согласуйте пилот и условный бюджет.','pilot'=>'Исполнитель передаёт фактический KPI.','review'=>'Заказчик принимает результат или отправляет на доработку.','accepted'=>'Пилот принят. Кейс включён в репутацию.','rejected'=>'Исполнитель передаёт повторное измерение.'];echo e($msg[$p['stage']]);?></p><?=linkbtn((in_array($p['stage'],['new','matched'])&&$p['stage']==='new'?'match':'pilot').'.php?id='.$id,'Открыть этап')?> <div style="margin-top:9px"><?=linkbtn('learn.php?id='.$id,'Учебный маршрут','ghost')?> <?=linkbtn('talent.php?id='.$id,'Микропроект','ghost')?></div></div></div></div><div class="twocol"><section class="sheet"><h2>Задачи и сроки</h2><?php foreach($p['tasks'] as $t):?><div class="taskline <?=$t['done']?'complete':''?>"><span><?=e($t['title'])?><br><small><?=e($t['due'])?>, <?=e($t['by'])?></small></span><?=actionBtn('toggleTask',$ret,$id,$t['done']?'Возобновить':'Готово','ghost',['tid'=>$t['id']])?></div><?php endforeach;?><?=formStart('task',$ret,$id)?><?=field('Название задачи','task')?><?=field('Срок','due',date('Y-m-d'),'date')?><button class="btn ghost">Добавить задачу</button></form></section><section class="sheet"><h2>История и комментарии</h2><?php foreach(array_reverse($p['history']) as $h):?><div class="event"><small><?=e(substr($h['at'],0,16))?>, <?=e($h['by'])?></small><p><?=e($h['text'])?></p></div><?php endforeach;?><?=formStart('note',$ret,$id)?><label>Комментарий<textarea name="note" required maxlength="1000"></textarea></label><button class="btn ghost">Добавить запись</button></form></section></div><?php }
}elseif($page==='diagnosis'){head('Диагностика');if($U['role']!=='business'){echo '<div class="sheet"><p>Создавать заявки может заказчик. Доступные проекты находятся в CRM.</p>'.linkbtn('crm.php','Открыть CRM').'</div>';}else{?><div class="sheet narrow"><h2>Новая заявка</h2><?=formStart('create','diagnosis.php')?><?=field('Краткое название','title')?><?=selectField('Отрасль','industry',['Розничная торговля','Логистика','Производство','Образование','Услуги','Другое'])?><?=selectField('Проблема','problem',['Ручная обработка документов','Долгие ответы клиентам','Ошибки при планировании','Контроль качества','Другое'])?><label>Опишите ситуацию<textarea name="description" required maxlength="2000"></textarea></label><?=selectField('Единица KPI','unit',['минут на операцию','часов в неделю','ошибок на 100 операций','рублей на операцию'])?><?=field('Текущее значение KPI','baseline','30','number','required min="0.01" step="0.01"')?><?=field('Целевое значение KPI (меньше исходного)','target','15','number','required min="0" step="0.01"')?><?=field('Лимит бюджета пилота, ₽','budget','50000','number','required min="1" step="1"')?><button class="btn gold">Создать заявку</button></form></div><?php }
}elseif($page==='match'){head('Подбор исполнителя');$p=selectProject();if($p){$id=$p['id'];$ret='match.php?id='.$id;$teams=array_values(array_filter($D['users'],fn($u)=>$u['role']==='it'));$terms=['Ручная обработка документов'=>['документ','автоматизац','данн'],'Долгие ответы клиентам'=>['чат','автоматизац','аналит'],'Ошибки при планировании'=>['аналит','данн','интеграц'],'Контроль качества'=>['ml','контроль','аналит']];$keys=$terms[$p['problem']]??[];foreach($teams as &$t){$s=0;foreach($keys as $k)if(preg_match('/'.preg_quote($k,'/').'/iu',$t['skills']))$s+=20;$t['cases']=acceptedCount($D,$t['id']);$t['score']=min(100,30+$s+min(20,$t['cases']*5));}unset($t);usort($teams,fn($a,$b)=>$b['score']<=>$a['score']);?><div class="sheet"><h2><?=e($p['title'])?></h2><div class="teamgrid"><?php foreach(array_slice($teams,0,3) as $t):?><article class="team"><span class="tag"><?=e($t['id']===5?'Начинающий + наставник':'Исполнитель')?></span><h3><?=e($t['company'])?></h3><p><?=e(str_replace(' · ', ', ', $t['skills']) ?: 'Компетенции не указаны')?></p><div class="bigscore"><?=$t['score']?> / 100</div><p>Принятых пилотов: <?=$t['cases']?></p><?php if(canBusiness($p,$U)&&in_array($p['stage'],['new','matched']))echo actionBtn('match',$ret,$id,$p['executor']===$t['id']?'Выбран':'Назначить','gold',['executor'=>$t['id']]);?></article><?php endforeach;?></div><p>Текущий исполнитель: <b><?=e(userName($p['executor']))?></b></p><?=linkbtn('pilot.php?id='.$id,'К пилоту','ghost')?></div><?php }
}elseif($page==='pilot'){head('Пилот');$p=selectProject();if($p){$id=$p['id'];$ret='pilot.php?id='.$id;$pilot=$p['pilot'];?><div class="notice">Демо-пилот без реальных платежей.</div><div class="sheet narrow"><h2><?=e($p['title'])?></h2><?=stageTag($p['stage'])?><p>Исполнитель: <?=e(userName($p['executor']))?></p><?php if(!$pilot&&$p['stage']==='matched'&&canBusiness($p,$U)):?><?=formStart('start',$ret,$id)?><?=field('Условный бюджет, ₽','budget',(string)$p['budget'],'number','required min="1" step="1"')?><?=field('Длительность, дней','days','14','number','required min="1" max="90" step="1"')?><p>Целевой KPI: <?=e($p['target'])?> <?=e($p['unit'])?></p><button class="btn gold">Согласовать пилот</button></form><?php elseif(!$pilot):?><p>Пилот ещё не согласован.</p><?=linkbtn('match.php?id='.$id,'К подбору','ghost')?><?php else:?><div class="stat"><div><strong><?=money($pilot['budget'])?></strong><small>условное эскроу</small></div><div><strong><?=e($pilot['days'])?></strong><small>дней</small></div><div><strong><?=e($pilot['target'])?></strong><small>целевой KPI</small></div></div><p>Фактический KPI: <b><?=e($pilot['actual']??'Не передан')?></b></p><?php if(canIT($p,$U)&&in_array($p['stage'],['pilot','rejected'])):?><?=formStart('measure',$ret,$id)?><?=field('Фактический KPI','actual',(string)($pilot['actual']??$pilot['target']),'number','required min="0" step="0.01"')?><button class="btn gold">Отправить на приёмку</button></form><?php endif;if(canBusiness($p,$U)&&$p['stage']==='review'):?><p><?=$pilot['actual']<=$pilot['target']?'Целевой KPI достигнут.':'Целевой KPI не достигнут.'?></p><div class="actions"><?php if($pilot['actual']<=$pilot['target'])echo actionBtn('accept',$ret,$id,'Принять результат');echo actionBtn('reject',$ret,$id,'На доработку','ghost');?></div><?php endif;endif;?></div><?=linkbtn(projectLink($id),'История пилота','ghost')?><?php }
}elseif($page==='learn'){head('Обучение');$p=selectProject();if($p){$id=$p['id'];$ret='learn.php?id='.$id;$items=['data'=>['Подготовить данные','Проверьте источники, доступы, персональные данные и качество выборки.'],'kpi'=>['Измерить исходный KPI','Зафиксируйте период измерения, единицу и контрольную выборку.'],'test'=>['Сравнить результат пилота','Сопоставьте до и после, проверьте ошибки и ограничения.']];?><div class="sheet"><h2>Прогресс: <?=count($p['learning'])?> / 3</h2><div class="progress"><i style="width:<?=count($p['learning'])/3*100?>%"></i></div><?php foreach($items as $k=>[$a,$b]):$done=in_array($k,$p['learning']);?><div class="taskline <?=$done?'complete':''?>"><span><b><?=e($a)?></b><br><small><?=e($b)?></small></span><?php if(canBusiness($p,$U))echo actionBtn('learn',$ret,$id,$done?'Снять отметку':'Завершить','ghost',['key'=>$k]);else echo $done?'Готово':'Не завершено';?></div><?php endforeach;?></div><?php }
}elseif($page==='talent'){head('Молодые специалисты');$p=selectProject();if($p){$id=$p['id'];$ret='talent.php?id='.$id;$edit=canIT($p,$U)||$U['role']==='operator';?><div class="twocol"><div class="sheet"><h2>Микропроект</h2><p>Наставник: <b><?=$p['mentor']?'Условно подключён':'Не подключён'?></b></p><?php if($edit)echo actionBtn('mentor',$ret,$id,$p['mentor']?'Отключить':'Подключить демо-наставника','ghost');?><div class="progress"><i style="width:<?=count($p['micro'])/3*100?>%"></i></div><?php foreach(['brief'=>'Разобрать постановку задачи','data'=>'Подготовить тестовые данные','report'=>'Оформить измеримый результат'] as $k=>$v):$done=in_array($k,$p['micro']);?><div class="taskline <?=$done?'complete':''?>"><span><?=e($v)?></span><?php if($edit)echo actionBtn('micro',$ret,$id,$done?'Возобновить':'Выполнено','ghost',['key'=>$k]);else echo $done?'Готово':'Не готово';?></div><?php endforeach;?></div><div class="sheet"><h2>Подтверждённые результаты</h2><p>Исполнитель: <?=e(userName($p['executor']))?></p><div class="metric"><small>Принятые пилоты исполнителя</small><strong><?=$p['executor']?acceptedCount($D,$p['executor']):0?></strong></div><?=linkbtn('pilot.php?id='.$id,'Перейти к пилоту','ghost')?></div></div><?php }
}elseif($page==='funnel'){head('Воронка для ЛПР');metrics($P);$v=max(0,min(10000000,(float)($_GET['visits']??1000)));$rates=[];foreach(['lead'=>18,'diag'=>60,'match'=>55,'pilot'=>30] as $k=>$def)$rates[$k]=max(0,min(100,(float)($_GET[$k]??$def)));?><div class="twocol"><section class="sheet"><h2>Калькулятор конверсии</h2><form method="get" class="fields"><?=field('Посещения лендинга','visits',(string)$v,'number','required min="0" max="10000000"')?><?php foreach(['lead'=>'В лид, %','diag'=>'В диагностику, %','match'=>'В подбор, %','pilot'=>'В пилот, %'] as $k=>$label)echo field($label,$k,(string)$rates[$k],'number','required min="0" max="100" step="0.1"');?><button class="btn gold">Пересчитать</button></form></section><section class="sheet"><h2>Расчётная конверсия</h2><?php $a=$v;foreach(['Посещения'=>null,'Лиды'=>'lead','Диагностика'=>'diag','Подбор'=>'match','Пилот'=>'pilot'] as $n=>$k){if($k)$a*=$rates[$k]/100;?><div class="funnelrow"><span><?=e($n)?></span><div class="funnelbar"><i style="width:<?=$v?100*$a/$v:0?>%"></i></div><b><?=round($a)?></b></div><?php }?><p>Конверсия в пилот: <b><?=$v?number_format(100*$a/$v,2,',',' '):'0'?>%</b></p></section></div><?php
}elseif($page==='profile'){head('Мой профиль');?><div class="twocol"><section class="sheet"><h2>Настройки кабинета</h2><?=formStart('profile','profile.php')?><?=field('Имя','name',$U['name'])?><?=field('Организация','company',$U['company'])?><label>Компетенции / должность<textarea name="skills" maxlength="200"><?=e($U['skills'])?></textarea></label><p class="muted">Почта: <?=e($U['email'])?>, Роль: <?=e(roleName($U['role']))?></p><button class="btn gold">Сохранить профиль</button></form></section><section class="sheet"><h2>Результаты</h2><?php metrics($P);?></section></div><?php }?>
</main></div><?php endif;?>
<footer class="footer"><div class="wrap footin"><a class="cairo" href="https://каиро.рф/"><img src="assets/cairo.svg" alt="Фирменный знак КАИРО"><div><strong>КАИРО</strong><small>Кубанский ИИ для развития образования</small></div></a><p>Демонстрационная версия BizIT</p></div></footer></body></html>
